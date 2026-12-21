"""
results/eval-task8-run.sh's points as the runner reads them, without a
database: the script builds each command line (with echo in place of
Python), and the runner's own parser, stage and matrix turn it into what
would run (task8_eval_compare installed: its methods and stages).

From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m pytest -q tests/test_task8_eval.py
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("agents", reason="needs openai-agents")

from premise_bench import task8_common as common
from premise_bench import task8_eval_compare as ev
from premise_bench import task8_hybrid_ol_compare as ol_compare

TAU_BENCH = Path(__file__).resolve().parents[1]
SCRIPT = TAU_BENCH / "results" / "eval-task8-run.sh"


@pytest.fixture(autouse=True)
def installed(monkeypatch: pytest.MonkeyPatch) -> None:
    """task8_eval_compare's methods and stages, on copies of the runner's tables (install() changes them in
    place, for its own process), so the other tests' runner is left as it is."""

    from premise_bench import task8_compare as compare

    monkeypatch.setattr(ol_compare, "METHODS", dict(ol_compare.METHODS))
    monkeypatch.setattr(ol_compare, "STAGES", dict(ol_compare.STAGES))
    monkeypatch.setattr(compare, "PROTECTED", compare.PROTECTED)
    ev.install()


def command(tmp_path: Path, database: str, point: str, **env: str) -> list[str]:
    """The arguments eval-task8-run.sh gives the runner for a point."""

    out = tmp_path / "out"
    log = Path(f"{out}.runner.log")
    log.unlink(missing_ok=True)
    environ = {**os.environ, "PY": "echo", "OUT": str(out), **env}
    environ.pop("TASK8_DATABASE_URL", None)
    if database != "pg":
        environ["TASK8_DATABASE_URL"] = "mssql+pyodbc://nobody@127.0.0.1:1/none"
    subprocess.run(["bash", str(SCRIPT), database, point], cwd=TAU_BENCH, env=environ, check=True,
                   capture_output=True)
    return shlex.split(log.read_text())


def chosen(arguments: list[str]) -> tuple[str, dict[str, Any], Any]:
    """The module, the matrix and the resolved settings of a command line."""

    assert arguments[0] == "-m"
    module, rest = arguments[1], arguments[2:]
    sampled, rest = ev.take(rest, "--sampled-latency")
    if sampled is not None:
        # E1 and E8 replay the calibration's real calls; E6 draws from the history calibration.
        assert sampled.split("/")[-1] in ("task8-replay.json", "history-from-task8.json")
        assert "eval-calibration-gpt-4o/" in sampled
    args = ol_compare.make_parser().parse_args(rest)
    alone = rest[0] == "oltp"
    resolved = ol_compare.resolved(args)
    return module, ol_compare.matrix(resolved, alone=alone), resolved


def test_e1_rate_points(tmp_path: Path) -> None:
    # A point's requests arrive for about 2 minutes, but at least 10 of them: max(2R, 10) requests at R a minute,
    # rounded up to the stage's 5 a worker (a set's directory keeps one requests-per-worker for --resume).
    # At most the 160 request fixtures: 160 at 128 a minute, 75 s.
    points = {2: (2, 5, 300.0), 4: (2, 5, 150.0), 8: (4, 5, 150.0), 16: (7, 5, 131.25), 32: (13, 5, 121.875),
              64: (26, 5, 121.875), 128: (32, 5, 75.0)}
    for rate, (workers, per_worker, measure) in points.items():
        module, matrix, resolved = chosen(command(tmp_path, "pg", f"e1-rate-{rate}"))
        assert module == "premise_bench.task8_eval_compare"
        assert matrix["methods"] == ["plain", "long-ssi", "dory-c2"]
        assert matrix["workers"] == [workers] and matrix["requests_per_worker"] == per_worker
        assert matrix["arrival_rates"] == [pytest.approx(rate / 60)]
        assert matrix["policies"] == ["hotspot:0.9"] and matrix["reasoning_seconds"] == [0.0]
        assert matrix["oltp"]["streams"] == [0]
        assert (resolved.deadline, resolved.warmup, resolved.measure) == (100.0, 0.0, measure)
        # The requests that arrive in the measured time are the manifest's.
        assert workers * per_worker == min(-(-max(2 * rate, 10) // 5) * 5, 160) == pytest.approx(rate * measure / 60)


def test_e1_high_points(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Above 128 a minute: Plain and Dory on pg (Long-SSI with METHODS), the set's lines on 2pl and occ; 1024 request
    # fixtures and up to 256 requests in flight, in databases of their own; E1's window up to the fixtures, and 128
    # again with e1-rate-128's window.
    fake = tmp_path / "python"
    fake.write_text('#!/bin/bash\necho "$TASK8_REQUEST_FIXTURES $TASK8_MAX_WORKERS $TASK8_DATABASE"\necho "$@"\n')
    fake.chmod(0o755)
    monkeypatch.setattr(common, "MAX_WORKERS", 256)
    monkeypatch.setattr(common, "REQUEST_FIXTURES", 1024)
    points = {128: (32, 75.0), 256: (103, 120.703125), 512: (204, 119.53125), 1024: (204, 59.765625)}
    out = tmp_path / "out"
    mssql = {"TASK8_DATABASE_URL": "mssql+pyodbc://u:p@h:1/master?driver=x"}
    sets = (("pg", {}, "tau2_task8_f1024", ["plain", "dory-c2"]),
            ("pg", {"METHODS": "long-ssi"}, "tau2_task8_f1024", ["long-ssi"]),
            ("2pl", mssql, "tau2_task8_ulock_f1024", ["long-ssi"]),
            ("occ", mssql, "tau2_task8_occ_f1024", ["long-ssi", "long-cache"]))
    environ = {k: v for k, v in os.environ.items() if not k.startswith("TASK8_") and k != "METHODS"}
    for set_name, given, database, methods in sets:
        for rate, (workers, measure) in points.items():
            log = Path(f"{out}.runner.log")
            log.unlink(missing_ok=True)
            subprocess.run(["bash", str(SCRIPT), set_name, f"e1-high-{rate}"], cwd=TAU_BENCH, check=True,
                           capture_output=True, env={**environ, **given, "PY": str(fake), "OUT": str(out)})
            env_line, args_line = log.read_text().splitlines()[:2]
            assert env_line == f"1024 256 {database}"
            _, matrix, resolved = chosen(shlex.split(args_line))
            assert matrix["methods"] == methods and matrix["policies"] == ["hotspot:0.9"]
            assert matrix["workers"] == [workers] and matrix["requests_per_worker"] == 5
            assert matrix["arrival_rates"] == [pytest.approx(rate / 60)] and resolved.measure == measure
            assert workers * 5 == pytest.approx(rate * measure / 60)


def test_more_fixtures_need_a_database_of_their_own() -> None:
    probe = ("from premise_bench import task8_common as t;"
             "print(t.REQUEST_FIXTURES, t.MAX_WORKERS, t.POOL_SIZE, t.TARGET_SEATS, t.PRIVATE_GROUPS)")
    base = {k: v for k, v in os.environ.items() if not k.startswith("TASK8_")}

    def run(**env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, "-c", probe], cwd=TAU_BENCH, env={**base, **env}, capture_output=True,
                              text=True)

    assert run().stdout.split() == ["160", "48", "53", "400", "160"]
    done = run(TASK8_REQUEST_FIXTURES="1024", TASK8_MAX_WORKERS="256", TASK8_DATABASE="tau2_task8_f1024")
    assert done.stdout.split() == ["1024", "256", "261", "2128", "1024"], done.stderr
    mssql = "mssql+pyodbc://u:p@h:1/master?driver=x"
    done = run(TASK8_REQUEST_FIXTURES="1024", TASK8_MAX_WORKERS="256", TASK8_DATABASE="tau2_task8_ulock_f1024",
               TASK8_DATABASE_URL=mssql, TASK8_MSSQL_UPDATE_LOCKS="1")
    assert done.stdout.split() == ["1024", "256", "261", "2128", "1024"], done.stderr
    for env in ({}, {"TASK8_DATABASE_URL": mssql, "TASK8_MSSQL_UPDATE_LOCKS": "1"},
                {"TASK8_DATABASE_URL": mssql, "TASK8_MSSQL_TABLES": "memory"}):
        refused = run(TASK8_REQUEST_FIXTURES="1024", **env)
        assert refused.returncode != 0 and "a TASK8_DATABASE of its own" in refused.stderr


def test_e1_skew_and_the_sets(tmp_path: Path) -> None:
    _, matrix, _ = chosen(command(tmp_path, "2pl", "e1-skew"))
    assert matrix["methods"] == ["long-ssi"] and matrix["workers"] == [4] and matrix["requests_per_worker"] == 5
    assert matrix["arrival_rates"] == [pytest.approx(8 / 60)]
    assert matrix["policies"] == ["hotspot:0", "hotspot:0.25", "hotspot:0.5", "hotspot:0.75", "hotspot:0.9",
                                  "hotspot:1"]
    _, matrix, resolved = chosen(command(tmp_path, "occ", "e1-skew", RATE="32"))
    assert matrix["methods"] == ["long-ssi", "long-cache"] and matrix["workers"] == [13]
    assert matrix["requests_per_worker"] == 5 and resolved.measure == 121.875
    # At 64 a minute hotspot:0.9 is e1-rate-64's run, with the same requests in the same window.
    _, rate, at = chosen(command(tmp_path, "pg", "e1-rate-64"))
    _, matrix, resolved = chosen(command(tmp_path, "pg", "e1-skew-64"))
    assert matrix["policies"] == ["hotspot:0", "hotspot:0.25", "hotspot:0.5", "hotspot:0.75", "hotspot:1"]
    assert {**matrix, "policies": None} == {**rate, "policies": None} and rate["policies"] == ["hotspot:0.9"]
    assert (resolved.deadline, resolved.warmup, resolved.measure) == (at.deadline, at.warmup, at.measure)


def test_e8_points(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Procedures are refused but on memory-optimized tables, which the run's environment names (occ).
    monkeypatch.setattr(common, "MSSQL", True)
    monkeypatch.setattr(common, "MSSQL_MEMORY", True)
    # E1's window: 10 requests at 2 and 4 a minute, 15 at 6 (5 a worker); the OLTP transactions arrive as long.
    points = {"e8-A1": (4, 50, 2, 150.0), "e8-A2": (4, 70, 2, 150.0), "e8-A3": (4, 90, 2, 150.0),
              "e8-T1": (2, 70, 2, 300.0), "e8-T3": (6, 70, 3, 150.0)}
    for point, (rate, streams, workers, window) in points.items():
        for database in ("pg", "occ"):
            _, matrix, resolved = chosen(command(tmp_path, database, point))
            assert matrix["workers"] == [workers] and matrix["requests_per_worker"] == 5
            assert matrix["arrival_rates"] == [pytest.approx(rate / 60)]
            assert matrix["oltp"]["streams"] == [streams] and matrix["oltp"]["think"] == 0.1  # 10 x streams a second
            assert matrix["oltp"]["mix"] == {"seat_hold": 50, "price_change": 0, "ops_retime": 50}
            assert matrix["policies"] == ["hotspot:0.8"] and resolved.durability == "relaxed"
            assert (resolved.deadline, resolved.warmup, resolved.measure) == (100.0, 0.0, window)
            assert resolved.oltp_seconds == window == pytest.approx(workers * 5 * 60 / rate)
            assert resolved.oltp_procedures == (database == "occ")
    _, matrix, resolved = chosen(command(tmp_path, "pg", "e8-agents-6"))
    assert matrix["oltp"]["streams"] == [0] and matrix["workers"] == [3] and resolved.measure == 150.0
    _, matrix, resolved = chosen(command(tmp_path, "occ", "e8-oltp"))
    assert matrix["oltp"]["streams"] == [50, 70, 90] and resolved.oltp_procedures
    assert resolved.oltp_durability == "relaxed" and resolved.seconds == 150


def test_e8_dory_on_2pl_counts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Dory (2PL): dory-c2 in the 2pl set, in a directory of its own. E8's relaxed durability leaves Change
    # Tracking off on SQL Server's disk-based tables, so Dory counts, with hybrid-ol's limits (not SQLite's 5 and 3).
    arguments = command(tmp_path, "2pl", "e8-A2", METHODS="dory-c2")
    _, matrix, resolved = chosen(arguments)
    assert matrix["methods"] == ["dory-c2"] and resolved.durability == "relaxed" and not resolved.oltp_procedures
    from premise_bench import task8_hybrid_ol as hybrid_ol
    from premise_bench import task8_openai_agents as agents

    monkeypatch.setattr(common, "MSSQL", True)
    monkeypatch.setattr(common, "MSSQL_MEMORY", False)
    assert "max_validations" not in agents.dory_settings(100.0)
    with hybrid_ol.installed(4 / 60, durability="relaxed"):
        settings = agents.dory_settings(100.0)
        assert settings["max_validations"] == settings["max_step_deviations"] == 1_000_000
        assert settings["outside_v_lock_timeout_ms"] == agents.MSSQL_OUTSIDE_V_LOCK_TIMEOUT_MS
    assert "max_validations" not in agents.dory_settings(100.0)


def test_e5_is_the_closed_loop_with_fixed_d(tmp_path: Path) -> None:
    arguments = command(tmp_path, "pg", "e5")
    assert arguments[:3] == ["-m", "premise_bench.task8_openai_agents_compare", "run"]
    assert "--sampled-latency" not in arguments
    given = dict(zip(arguments[3::2], arguments[4::2]))
    assert given["--reasoning-seconds"] == "0.25,0.5,1,2,4,5,8"
    # One round of 30 requests at once (3 a worker until 2026-12-20).
    assert (given["--workers"], given["--requests-per-worker"], given["--policies"]) == ("30", "1", "hotspot:0.9")
    assert given["--llm"] == "fake" and given["--methods"] == "plain,long-ssi,dory-c2"
    assert given["--deadline"] == "5400"  # Long-SSI takes over the default 1200 s from d 4 s on


def test_the_script_refuses_a_wrong_database(tmp_path: Path) -> None:
    environ = {**os.environ, "PY": "echo", "OUT": str(tmp_path / "out")}
    environ.pop("TASK8_DATABASE_URL", None)
    done = subprocess.run(["bash", str(SCRIPT), "occ", "e1-skew"], cwd=TAU_BENCH, env=environ, capture_output=True,
                          text=True)
    assert done.returncode == 1 and "set TASK8_DATABASE_URL" in done.stderr
