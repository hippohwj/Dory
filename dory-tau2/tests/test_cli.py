"""python -m dory_tau2: the oracle check of two tasks and its report, and
run's refusal of τ²'s worker processes."""

from __future__ import annotations

from pathlib import Path

import pytest

from dory_tau2.__main__ import load_results, main, summary


def test_the_oracle_check_compares_both_runs(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    prefix = str(tmp_path / "check")  # τ² saves a run under an absolute name as it is
    main(["oracle", "--task-ids", "7", "8", "--max-concurrency", "2", "--save-to", prefix])
    out = capsys.readouterr().out
    assert "tasks whose rewards differ: none" in out
    ours, plain = load_results(f"{prefix}-dory/results.json"), load_results(f"{prefix}-tau2/results.json")
    mine, theirs = summary(ours), summary(plain)
    assert mine["avg_reward"] == theirs["avg_reward"] == 1.0
    assert mine["model_calls"] == theirs["model_calls"]
    assert (mine["attempts"], mine["validates"], mine["tables_match_tau2"]) == (2, 2, "2/2")
    main(["report", f"{prefix}-dory/results.json", "--baseline", f"{prefix}-tau2/results.json"])
    assert "tables_match_tau2   2/2" in capsys.readouterr().out


def test_run_refuses_worker_processes(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        main(["run", "--database-url", f"sqlite:///{tmp_path / 'a.sqlite'}", "--domain", "airline", "--workers", "2"])
