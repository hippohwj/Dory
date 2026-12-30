"""
final-report/scripts/eval-task8-run.sh's points as the runner reads them, without a
database: the script builds each command line (with echo in place of
Python), and the runner's own parser, stage and matrix turn it into what
would run (task8_eval_compare installed: its methods and stages).

From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m pytest -q tests/test_task8_eval.py
"""

from __future__ import annotations

import json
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
SCRIPT = TAU_BENCH.parent / "final-report" / "scripts" / "eval-task8-run.sh"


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


def test_the_real_model_s_points(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    model = {"TASK8_LLM_MODEL": "gpt-4o", "TASK8_LLM_BASE_URL": "http://127.0.0.1:1/v1", "TASK8_LLM_API_KEY": "secret-key",
             "TASK8_LLM_CALL_CAP": "400", "METHODS": "dory-c2"}
    for name, value in model.items():
        monkeypatch.setenv(name, value)
    arguments = command(tmp_path, "pg", "real-32")
    assert "--sampled-latency" not in arguments and "secret-key" not in " ".join(arguments)
    _, matrix, resolved = chosen(arguments)
    _, replayed, _ = chosen(command(tmp_path, "pg", "e1-rate-32", METHODS="dory-c2"))
    # e1-rate-32's requests, on the real model at its own speed, with the 300 s deadline.
    assert (resolved.llm, resolved.llm_model, resolved.deadline) == ("real", "gpt-4o", 300.0)
    same = ("workers", "requests_per_worker", "policies", "arrival_rates", "reasoning_seconds", "seeds", "methods")
    assert {k: matrix[k] for k in same} == {k: replayed[k] for k in same}
    _, matrix, resolved = chosen(command(tmp_path, "pg", "real-check"))
    assert matrix["workers"] == [1] and matrix["requests_per_worker"] == 2 and matrix["policies"] == ["hotspot:0"]
    assert resolved.llm == "real"

    # Nothing is paid twice, and never without a cap: no run into a directory that is there, one method, a cap.
    def refused(**env: str) -> str:
        done = subprocess.run(["bash", str(SCRIPT), "pg", "real-32"], cwd=TAU_BENCH, capture_output=True, text=True,
                              env={**os.environ, "PY": "echo", "OUT": str(tmp_path / "new"), **env})
        assert done.returncode != 0 and not (tmp_path / "new.runner.log").exists()
        return done.stderr

    (tmp_path / "there").mkdir()
    assert "not resumed" in refused(OUT=str(tmp_path / "there"))
    assert "one method" in refused(METHODS="plain,dory-c2")
    assert "TASK8_LLM_CALL_CAP" in refused(TASK8_LLM_CALL_CAP="")


def test_e1_high_points(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Above 128 a minute: Plain and Dory on pg (Long-SSI with METHODS), the set's lines on 2pl and occ; 1024 request
    # fixtures and up to 256 requests in flight from one client process, in databases of their own; E1's window up to
    # the fixtures, and 128 again with e1-rate-128's window.
    fake = tmp_path / "python"
    fake.write_text('#!/bin/bash\necho "$TASK8_REQUEST_FIXTURES $TASK8_MAX_WORKERS $TASK8_CLIENTS $TASK8_DATABASE"\necho "$@"\n')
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
            assert env_line == f"1024 256 1 {database}"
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


def test_e1_wide_and_dory_points(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # e1-wide: e1-rate's and e1-skew-64's requests with 256 in flight at most, more than any point has.
    # e1-dory: e1-rate's and e1-high's points with Dory alone, on SQL Server.
    fake = tmp_path / "python"
    fake.write_text('#!/bin/bash\necho "${TASK8_REQUEST_FIXTURES:-160} $TASK8_MAX_WORKERS ${TASK8_DATABASE:-own}"\n'
                    'echo "$@"\n')
    fake.chmod(0o755)
    monkeypatch.setattr(common, "MAX_WORKERS", 256)
    environ = {k: v for k, v in os.environ.items() if not k.startswith("TASK8_") and k != "METHODS"}
    mssql = {"TASK8_DATABASE_URL": "mssql+pyodbc://u:p@h:1/master?driver=x"}

    def run(set_name: str, point: str) -> tuple[str, dict[str, Any], Any]:
        out = tmp_path / "out"
        log = Path(f"{out}.runner.log")
        log.unlink(missing_ok=True)
        subprocess.run(["bash", str(SCRIPT), set_name, point], cwd=TAU_BENCH, check=True, capture_output=True,
                       env={**environ, **({} if set_name == "pg" else mssql), "PY": str(fake), "OUT": str(out)})
        env_line, args_line = log.read_text().splitlines()[:2]
        _, matrix, resolved = chosen(shlex.split(args_line))
        return env_line, matrix, resolved

    _, at_64, resolved_64 = chosen(command(tmp_path, "pg", "e1-rate-64"))
    _, at_128, resolved_128 = chosen(command(tmp_path, "pg", "e1-rate-128"))
    for set_name, methods in (("pg", ["long-ssi"]), ("2pl", ["long-ssi"]), ("occ", ["long-ssi", "long-cache"])):
        env_line, matrix, resolved = run(set_name, "e1-wide-64")
        assert env_line == "160 256 own" and matrix["methods"] == methods
        assert matrix["policies"] == ["hotspot:0.5", "hotspot:0.75", "hotspot:0.9", "hotspot:1"]
        assert {**matrix, "policies": None, "methods": None} == {**at_64, "policies": None, "methods": None}
        assert (resolved.deadline, resolved.measure) == (resolved_64.deadline, resolved_64.measure)
        env_line, matrix, resolved = run(set_name, "e1-wide-128")
        assert env_line == "160 256 own" and {**matrix, "methods": None} == {**at_128, "methods": None}
        assert (resolved.deadline, resolved.measure) == (resolved_128.deadline, resolved_128.measure)
    for set_name, database in (("2pl", "tau2_task8_ulock_f1024"), ("occ", "tau2_task8_occ_f1024")):
        for rate in (2, 4, 8, 16, 32, 64, 128):
            env_line, matrix, resolved = run(set_name, f"e1-dory-{rate}")
            _, at, as_rate = chosen(command(tmp_path, "pg", f"e1-rate-{rate}"))
            assert env_line == "160 256 own" and matrix["methods"] == ["dory-c2"]
            assert {**matrix, "methods": None} == {**at, "methods": None} and resolved.measure == as_rate.measure
        monkeypatch.setattr(common, "REQUEST_FIXTURES", 1024)
        env_line, matrix, resolved = run(set_name, "e1-dory-256")
        monkeypatch.setattr(common, "REQUEST_FIXTURES", 160)
        assert env_line == f"1024 256 {database}" and matrix["methods"] == ["dory-c2"]
        assert matrix["workers"] == [103] and resolved.measure == 120.703125


def test_e8_dory_on_2pl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Dory (2PL): dory-c2 in the 2pl set, in a directory of its own.
    arguments = command(tmp_path, "2pl", "e8-A2", METHODS="dory-c2")
    _, matrix, resolved = chosen(arguments)
    assert matrix["methods"] == ["dory-c2"] and resolved.durability == "relaxed" and not resolved.oltp_procedures
    from premise_bench import task8_openai_agents as agents

    monkeypatch.setattr(common, "MSSQL", True)
    monkeypatch.setattr(common, "MSSQL_MEMORY", False)
    settings = agents.dory_settings(100.0)
    assert settings["outside_v_lock_timeout_ms"] == agents.MSSQL_OUTSIDE_V_LOCK_TIMEOUT_MS
    assert settings["K"] == agents.K and settings["skip_read_only"] is True


def test_e5_is_the_closed_loop_with_fixed_d(tmp_path: Path) -> None:
    arguments = command(tmp_path, "pg", "e5")
    assert arguments[:3] == ["-m", "premise_bench.task8_openai_agents_compare", "run"]
    assert "--sampled-latency" not in arguments
    given = dict(zip(arguments[3::2], arguments[4::2]))
    assert given["--reasoning-seconds"] == "0.1,0.25,0.5,1,2,4,5,8"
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


CLIENT = """
import json, os, sys, time
from premise_bench import task8_eval_method as em
part, out, manifest = sys.argv[1], sys.argv[2], json.load(open(sys.argv[3]))
i, n = map(int, part.split("/"))
release = em.told_release()
time.sleep(max(0.0, release - time.monotonic()))
mine = manifest["requests"][i::n]
records = [{"request_id": r["request_id"], "arrival": 0.1 * (i + n * k), "start": 0.1 * (i + n * k) + 0.01 * i,
            "end": 1.0 + i, "outcome": "booked"} for k, r in enumerate(mine)]
json.dump({"method": "dory-c2", "released": release, "env": os.environ["TASK8_MAX_WORKERS"], "records": records,
           "batch_seconds": 1.0 + i, "pools": [{"database": "business", "size": 5}],
           "hybrid_ol": {"rate": 10.0, "requests": len(mine), "in_flight_limit": 4, "waited": i, "oltp": None},
           "transactions": [[0.5 - 0.1 * i, 1.0, "commit"]],
           "workflows": {r["request_id"]: "SUCCESS" if r in mine else None for r in manifest["requests"]}},
          open(out, "w"))
"""


def test_several_clients_make_one_run(tmp_path: Path) -> None:
    from premise_bench import task8_eval_method as em

    manifest = {"requests": [{"request_id": f"r{i}"} for i in range(7)]}
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest))
    outputs, cores = em.run_clients(3, [], 10, lambda part, argv, out: [
        sys.executable, "-c", CLIENT, part, str(out), str(path)])
    assert len(cores) == 3 and {o["env"] for o in outputs} == {"4"}  # the requests in flight, divided
    assert len({o["released"] for o in outputs}) == 1  # one release
    result = em.together(outputs, manifest, cores)
    assert [r["request_id"] for r in result["records"]] == [f"r{i}" for i in range(7)]  # each once, in order
    assert [r["arrival"] for r in result["records"]] == pytest.approx([0.1 * i for i in range(7)])
    block = result["hybrid_ol"]
    assert (block["rate"], block["requests"], block["in_flight_limit"], block["waited"]) == (10.0, 7, 12, 3)
    assert block["max_in_flight"] == 7 and block["clients"] == 3 and block["client_cores"] == cores
    assert block["start_lag_seconds"] == {"mean": pytest.approx(0.06 / 7, abs=1e-6), "max": 0.02}
    assert result["batch_seconds"] == 3.0 and [t[0] for t in result["transactions"]] == pytest.approx([0.3, 0.4, 0.5])
    assert [p["client"] for p in result["pools"]] == [0, 1, 2]
    assert result["workflows"] == {f"r{i}": "SUCCESS" for i in range(7)}
    rows = {f"task8-dory-c2-RUN-r{i}": "SUCCESS" for i in range(7)}
    assert em.system_database(result, "RUN", "dory-c2", rows) == {
        "expected": 7, "found": 7, "missing": [], "unexpected": []}
    records = {r["request_id"]: r for r in result["records"]}
    # A request that timed out needs no row, and one that committed all the same is not unexpected.
    records["r3"]["outcome"] = "timed_out"
    without = {wid: status for wid, status in rows.items() if not wid.endswith("r3")}
    for statuses in (rows, without, {**without, "task8-dory-c2-RUN-r3": "CANCELLED"}):
        found = em.system_database(result, "RUN", "dory-c2", statuses)
        assert found == {"expected": 6, "found": 6, "missing": [], "unexpected": []}
    result["workflows"]["r3"] = "NOT_STARTED"
    assert em.system_database(result, "RUN", "dory-c2", rows)["unexpected"] == ["task8-dory-c2-RUN-r3"]
    records["r3"]["outcome"], result["workflows"]["r3"] = "booked", "ERROR"
    assert em.system_database(result, "RUN", "dory-c2", without)["missing"] == ["task8-dory-c2-RUN-r3"]
    with pytest.raises(SystemExit, match="did not get ready"):
        em.run_clients(2, [], 10, lambda part, argv, out: [sys.executable, "-c", "raise SystemExit(3)"])


def test_a_client_runs_its_share_at_the_plan_s_times(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    from premise_bench import task8_eval_method as em
    from premise_bench import task8_hybrid_ol as ol

    manifest = common.make_manifest(5, "hotspot:0.9", 0, 2)
    plan = ol.arrivals(manifest, 20.0)
    told = time.monotonic() + 0.3
    seen: dict[str, float] = {}
    for number in range(3):
        monkeypatch.setitem(ol._client, "part", (number, 3, lambda: told))
        outcome = ol.open_workers(manifest, lambda req: {**common.ended(req, "failed", "x")}, 20.0, deadline=5.0)
        seen.update({r["request_id"]: r["arrival"] for r in outcome["records"]})
        assert len(outcome["records"]) == len(range(number, 10, 3))
    assert seen == plan  # every request once, at the time it has in the whole plan
    argv = ["--variant", "plain", "--out", "a.json", "--manifest", "m.json"]
    command = em.client_command("1/4", argv, Path("b.json"))
    assert command[3:] == ["premise_bench.task8_eval_method", "--part", "1/4", "--variant", "plain", "--manifest",
                           "m.json", "--out", "b.json"]
    assert em.clients_from_env({}) == 1 and em.clients_from_env({"TASK8_CLIENTS": "4"}) == 4
    with pytest.raises(ValueError):
        em.clients_from_env({"TASK8_CLIENTS": "0"})
