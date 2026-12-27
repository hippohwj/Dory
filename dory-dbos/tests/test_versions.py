"""The version of a marked step (dbos/_dory_version.py).

@DBOS.step(dory=True) marks a step for Dory workflows; one without dory is
refused there. The version is part of the step's request: without a declared
one it is a digest of the function's code, which follows a changed prompt string or default
argument but not a renamed local variable, and is the same in every
process whatever its hash seed. The workflow tests run on SQLite and
PostgreSQL.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
import uuid
from pathlib import Path
from typing import Any, Optional

import pytest

from conftest import Business
import dory
from dbos import DBOS, SetWorkflowID
from dbos._dory_version import code_version
from dory import DoryError, Reason
from dory._function import FunctionRun

ROOT = Path(__file__).resolve().parents[1]
CORE = Path(dory.__file__).resolve().parents[1]  # where the dory package was imported from


def run(workflow: Any, *args: Any) -> Any:
    with SetWorkflowID(f"wf-{uuid.uuid4().hex[:8]}"):
        return workflow(*args)


@pytest.fixture
def versions(monkeypatch: pytest.MonkeyPatch) -> dict[str, Optional[str]]:
    """The version in every step's request, by the step's function name."""
    seen: dict[str, Optional[str]] = {}
    reason_call = FunctionRun.reason_call

    def spy(self: FunctionRun, request: Any, call: Any, name: str) -> Any:
        seen[name.rsplit(".", 1)[-1]] = request["version"]
        return reason_call(self, request, call, name)

    monkeypatch.setattr(FunctionRun, "reason_call", spy)
    return seen


def test_dory_true_marks_a_step(
    dbos: None, business: Business, versions: dict[str, Optional[str]]
) -> None:
    calls: list[str] = []

    @DBOS.step(dory=True)
    def propose(order: str) -> str:
        calls.append(order)
        return f"refund {order}"

    @DBOS.step(dory={"version": "review-v2"})
    def review(proposal: str) -> str:
        return f"{proposal}: approved"

    @DBOS.workflow(dory=True)
    def wf(order: str) -> str:
        return review(propose(order))

    DBOS.launch()
    assert run(wf, "o-42") == "refund o-42: approved"
    assert calls == ["o-42"]  # V took the recorded result
    assert versions == {"propose": code_version(propose), "review": "review-v2"}
    assert versions["propose"].startswith("code:")  # type: ignore[union-attr]


def test_a_step_without_dory_is_refused(dbos: None, business: Business) -> None:
    @DBOS.step()
    def notify(order: str) -> None:
        pass

    @DBOS.workflow(dory=True)
    def wf(order: str) -> str:
        notify(order)
        return order

    DBOS.launch()
    with pytest.raises(DoryError) as info:
        run(wf, "o-42")
    assert info.value.reason is Reason.UNSUPPORTED
    assert "a step without @DBOS.step(dory=True)" in str(info.value)


def test_the_digest_follows_the_code() -> None:
    def propose(order: dict[str, Any]) -> str:
        prompt = "Propose a refund for this order."
        return f"{prompt} {order}"

    def renamed(order: dict[str, Any]) -> str:
        text = "Propose a refund for this order."
        return f"{text} {order}"

    def reworded(order: dict[str, Any]) -> str:
        prompt = "Propose a refund for this order, in cents."
        return f"{prompt} {order}"

    def tuned(order: dict[str, Any], temperature: float = 0.0) -> str:
        return f"{temperature} {order}"

    def retuned(order: dict[str, Any], temperature: float = 0.7) -> str:
        return f"{temperature} {order}"

    assert code_version(propose) == code_version(renamed)
    assert code_version(propose) != code_version(reworded)
    assert code_version(tuned) != code_version(retuned)


def test_the_digest_is_the_same_in_every_process(tmp_path: Path) -> None:
    (tmp_path / "steps.py").write_text(
        textwrap.dedent(
            """
            def classify(reply):
                return reply in {"approve", "reject", "escalate"}  # a frozenset constant
            """
        )
    )
    script = "import steps; from dbos._dory_version import code_version; print(code_version(steps.classify))"
    digests = {
        subprocess.run(
            [sys.executable, "-c", script],
            cwd=tmp_path,
            env={"PYTHONPATH": f"{tmp_path}:{ROOT}:{CORE}", "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        for seed in ("1", "2", "3")
    }
    assert len(digests) == 1 and digests.pop().startswith("code:")
