"""
task8_compare's runner on a small matrix (2 workers x 4 requests, private
and h = 1, d = 0.05 s, every method, one seed), run through its command
line: every run valid, with its own run ID, workflow IDs and manifest;
the output files consistent with each other; --resume runs nothing again,
and refuses another --requests-per-worker; and on private inventory no
serialization failure saw changed data. The matrix's limits (workers,
requests per worker, the fixtures) are checked without running anything.

Needs the database connect_db() uses (TAU2_POSTGRES_*), dory-dbos and
dory-core on PYTHONPATH; uses its own database, TASK8_DATABASE
(tau2_task8_test). From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m pytest -q tests/test_task8_compare.py
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("TASK8_DATABASE", "tau2_task8_test")

import pytest

if not os.environ.get("TAU2_POSTGRES_HOST"):
    pytest.skip("needs TAU2_POSTGRES_HOST", allow_module_level=True)
pytest.importorskip("dbos._dory_adapter", reason="needs dory-dbos")
pytest.importorskip("dory")

from premise_bench import task8_common as t8
from premise_bench import task8_compare as compare

TAU_BENCH = Path(__file__).resolve().parents[1]
MATRIX = ["--workers", "2", "--policies", "private,hotspot:1", "--reasoning-seconds", "0.05", "--seeds", "0"]


def runner(output: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "premise_bench.task8_compare", "run", *MATRIX,
         "--output", str(output), *extra],
        cwd=TAU_BENCH,
        env={**os.environ, "TASK8_DATABASE": t8.TASK8_DATABASE},
        capture_output=True,
        text=True,
        timeout=900,
    )


def lines(path: Path) -> list[dict]:
    return [json.loads(text) for text in path.read_text().splitlines()]


@pytest.fixture(scope="module")
def output(tmp_path_factory):
    try:
        t8.odbc_config()
    except RuntimeError as e:
        pytest.skip(str(e))
    out = tmp_path_factory.mktemp("compare") / "run"
    done = runner(out)
    assert done.returncode == 0, done.stdout + done.stderr
    return out


def test_every_run_is_valid_and_its_own(output):
    runs = lines(output / "runs.jsonl")
    config = json.loads((output / "config.json").read_text())

    assert {(r["method"], r["policy"]) for r in runs} == {
        (m, p) for m in compare.METHODS for p in ("private", "hotspot:1")
    }
    assert len({r["run_id"] for r in runs}) == 8
    for r in runs:
        assert r["valid"], (r["method"], r["run_id"], r["problems"])
        assert r["system_database"] == {"expected": 8, "found": 8, "missing": [], "unexpected": []}
        assert all(p["waits"] == 0 and p["peak_checked_out"] <= p["size"] for p in r["pools"])
        manifest = json.loads((output / "manifests" / f"{r['config']}-s0.json").read_text())
        assert r["manifest_sha256"] == manifest["sha256"]
        assert r["requests_per_worker"] == manifest["requests_per_worker"] == 4
        assert len(manifest["requests"]) == 2 * 4
        result = json.loads(gzip.decompress((output / "runs" / f"{r['method']}-{r['run_id']}.json.gz").read_bytes()))
        assert result["run_id"] == r["run_id"]
        assert result["reasoning_seconds"] == 0.05
        assert result["server"]["max_connections"] and result["versions"]["dbos"]
    # Logs and outputs name no path outside the repository.
    for log in (output / "logs").iterdir():
        assert str(TAU_BENCH.parent) not in log.read_text(), log.name
    assert "(" not in config["server"]["server_version"]
    assert config["requests_per_worker"] == 4
    # The methods ran in the seeded order, the same one config.json records.
    for key in ("w2-priv-d0.05", "w2-h1-d0.05"):
        assert config["orders"][f"{key}-s0"] == compare.method_order(list(compare.METHODS), key, 0)
        ran = [r["method"] for r in runs if r["config"] == key]
        assert ran == config["orders"][f"{key}-s0"]


def test_requests_and_model_calls_match_the_runs(output):
    runs = {r["run_id"]: r for r in lines(output / "runs.jsonl")}
    requests = lines(output / "requests.jsonl")
    calls = lines(output / "model_calls.jsonl")

    assert len(requests) == 8 * 8
    assert all(r["run_id"] in runs and "trace" not in r for r in requests)
    assert all(r["workflow_status"] == "SUCCESS" for r in requests)
    assert len(calls) == sum(sum(r["reasoning"].values()) for r in requests)
    by_request = {}
    for call in calls:
        by_request.setdefault((call["run_id"], call["request_id"]), []).append(call["stage"])
    for r in requests:
        assert len(by_request[(r["run_id"], r["request_id"])]) == sum(r["reasoning"].values())

    with open(output / "sweep.csv") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 8
    assert all(row["valid_runs"] == row["runs"] == "1" for row in rows)
    assert "| plain | 2 | private | 0.05 | 1 / 1 |" in (output / "summary.md").read_text()


def test_private_inventory_never_shows_a_changed_retry(output):
    """Nothing a private request reads is written by another, so a
    serialization failure's retry may never see changed data."""

    for r in lines(output / "requests.jsonl"):
        if r["policy"] != "private":
            continue
        assert r.get("serialization_failures", {}).get("changed", 0) == 0, r
        if r.get("dory"):
            assert r["dory"]["deviations"] == 0
            assert r["dory"]["conflicts_unchanged"] == r["dory"]["conflicts"]


def test_resume_runs_nothing_again(output):
    before = (output / "runs.jsonl").read_text()

    refused = runner(output)
    assert refused.returncode != 0 and "--resume" in refused.stderr

    done = runner(output, "--resume")
    assert done.returncode == 0, done.stdout + done.stderr
    assert (output / "runs.jsonl").read_text() == before
    assert len(lines(output / "requests.jsonl")) == 64


def test_resume_refuses_another_request_count(output):
    before = (output / "runs.jsonl").read_text()
    refused = runner(output, "--resume", "--requests-per-worker", "3")
    assert refused.returncode != 0
    assert "was run with 4 requests per worker, not 3" in refused.stderr
    assert (output / "runs.jsonl").read_text() == before


def matrix_args(**overrides) -> argparse.Namespace:
    args = {"stage": None, "workers": "48", "policies": "hotspot:0.9", "reasoning_seconds": "5",
            "seeds": "0", "methods": ",".join(compare.METHODS), "requests_per_worker": 3}
    return argparse.Namespace(**{**args, **overrides})


def test_matrix_limits():
    chosen = compare.matrix(matrix_args())
    assert chosen["workers"] == [t8.MAX_WORKERS] == [48]
    assert chosen["requests_per_worker"] == 3 and chosen["reasoning_seconds"] == [5.0]
    manifest = t8.make_manifest(48, "hotspot:0.9", 0, chosen["requests_per_worker"])
    assert len(manifest["requests"]) == 144
    assert {r["task_number"] for r in manifest["requests"]} == {0, 1, 2}
    assert compare.matrix(matrix_args(requests_per_worker=4, workers="40"))["requests_per_worker"] == 4
    for bad, words in [
        (matrix_args(workers="49"), "pools are sized for at most 48"),
        (matrix_args(requests_per_worker=4), "48 workers x 4 requests; the fixtures hold 160"),
        (matrix_args(requests_per_worker=0), "0 requests per worker"),
    ]:
        with pytest.raises(SystemExit, match=words):
            compare.matrix(bad)


# The three-call variant through the runner: 2 workers x 4 requests at h = 1.
THREE = ["--workers", "2", "--policies", "hotspot:1", "--reasoning-seconds", "0.05", "--seeds", "0", "--calls", "3"]


def three_call_runner(output: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "premise_bench.task8_compare", "run", *THREE,
         "--output", str(output), *extra],
        cwd=TAU_BENCH,
        env={**os.environ, "TASK8_DATABASE": t8.TASK8_DATABASE},
        capture_output=True,
        text=True,
        timeout=900,
    )


@pytest.fixture(scope="module")
def three_calls(tmp_path_factory, output):
    out = tmp_path_factory.mktemp("compare") / "three"
    done = three_call_runner(out)
    assert done.returncode == 0, done.stdout + done.stderr
    return out


def test_three_call_runs_are_valid_and_marked(three_calls, output):
    runs = lines(three_calls / "runs.jsonl")
    config = json.loads((three_calls / "config.json").read_text())

    assert config["reasoning_calls"] == 3
    assert [r["config"] for r in runs] == ["w2-h1-d0.05-c3"] * 4
    assert config["orders"]["w2-h1-d0.05-c3-s0"] == [r["method"] for r in runs]
    # The same requests as the four-call run at h = 1.
    manifest = json.loads((three_calls / "manifests" / "w2-h1-d0.05-c3-s0.json").read_text())
    four = json.loads((output / "manifests" / "w2-h1-d0.05-s0.json").read_text())
    assert manifest["sha256"] == four["sha256"]
    for r in runs:
        assert r["valid"], (r["method"], r["problems"])
        assert r["reasoning_calls"] == 3
        result = json.loads(gzip.decompress((three_calls / "runs" / f"{r['method']}-{r['run_id']}.json.gz").read_bytes()))
        assert result["reasoning_calls"] == 3
    requests = lines(three_calls / "requests.jsonl")
    assert len(requests) == 4 * 8
    assert all(r["reasoning_calls"] == 3 and r["reasoning"]["final_response"] == 0 for r in requests)
    calls = lines(three_calls / "model_calls.jsonl")
    assert len(calls) == sum(sum(r["reasoning"].values()) for r in requests)
    assert all(c["stage"] != "final_response" for c in calls)

    summary = (three_calls / "summary.md").read_text()
    assert "| method | C | policy | d | calls | valid / runs |" in summary
    assert "| plain | 2 | hotspot:1 | 0.05 | 3 | 1 / 1 |" in summary
    with open(three_calls / "sweep.csv") as file:
        reader = csv.DictReader(file)
        assert reader.fieldnames[:5] == ["method", "workers", "policy", "reasoning_seconds", "reasoning_calls"]
        assert {row["reasoning_calls"] for row in reader} == {"3"}


def test_four_call_runs_record_nothing_new(output):
    """The default records no call count: config, runs, requests and summaries as before the variant."""

    assert "reasoning_calls" not in json.loads((output / "config.json").read_text())
    assert not any("reasoning_calls" in r for r in lines(output / "runs.jsonl"))
    assert not any("reasoning_calls" in r for r in lines(output / "requests.jsonl"))
    assert "| method | C | policy | d | valid / runs |" in (output / "summary.md").read_text()
    with open(output / "sweep.csv") as file:
        assert "reasoning_calls" not in csv.DictReader(file).fieldnames


def test_resume_refuses_another_call_count(three_calls, output):
    before = (three_calls / "runs.jsonl").read_text()
    refused = runner(three_calls, "--resume")  # four calls on a three-call output
    assert refused.returncode != 0
    assert "was run with 3 reasoning calls per request, not 4" in refused.stderr
    assert (three_calls / "runs.jsonl").read_text() == before

    before = (output / "runs.jsonl").read_text()
    refused = runner(output, "--resume", "--calls", "3")
    assert refused.returncode != 0
    assert "was run with 4 reasoning calls per request, not 3" in refused.stderr
    assert (output / "runs.jsonl").read_text() == before


def test_summarize_keeps_three_and_four_calls_apart(three_calls, output, tmp_path):
    runs = lines(output / "runs.jsonl") + lines(three_calls / "runs.jsonl")
    summary = compare.write_summary(runs, compare.read_requests([output, three_calls]), tmp_path)

    assert "| plain | 2 | hotspot:1 | 0.05 | 4 | 1 / 1 |" in summary
    assert "| plain | 2 | hotspot:1 | 0.05 | 3 | 1 / 1 |" in summary
    with open(tmp_path / "sweep.csv") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 8 + 4
    assert sorted(r["reasoning_calls"] for r in rows if r["policy"] == "hotspot:1") == ["3"] * 4 + ["4"] * 4


def test_matrix_and_keys_for_three_calls():
    assert "reasoning_calls" not in compare.matrix(matrix_args())
    assert compare.matrix(matrix_args(calls=3))["reasoning_calls"] == 3
    with pytest.raises(SystemExit, match="5 reasoning calls per request"):
        compare.matrix(matrix_args(calls=5))
    assert compare.config_key(20, "hotspot:0.75", 5.0) == "w20-h0.75-d5"
    assert compare.config_key(20, "hotspot:0.75", 5.0, 3) == "w20-h0.75-d5-c3"


# The fake model through the runner: 2 workers x 4 requests at h = 1.
FAKE = ["--workers", "2", "--policies", "hotspot:1", "--reasoning-seconds", "0.05", "--seeds", "0", "--llm", "fake"]


@pytest.fixture(scope="module")
def fake_model(tmp_path_factory, output):
    pytest.importorskip("openai")
    out = tmp_path_factory.mktemp("compare") / "fake"
    done = subprocess.run(
        [sys.executable, "-m", "premise_bench.task8_compare", "run", *FAKE, "--output", str(out)],
        cwd=TAU_BENCH,
        env={**os.environ, "TASK8_DATABASE": t8.TASK8_DATABASE},
        capture_output=True,
        text=True,
        timeout=900,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return out


def test_fake_model_runs_are_valid_and_marked(fake_model, output):
    runs = lines(fake_model / "runs.jsonl")
    config = json.loads((fake_model / "config.json").read_text())

    assert config["llm"] == t8.llm_record(t8.LLMSettings(backend="fake", model=t8.FAKE_MODEL))
    assert [r["config"] for r in runs] == ["w2-h1-d0.05-fake"] * 4
    assert config["orders"]["w2-h1-d0.05-fake-s0"] == [r["method"] for r in runs]
    manifest = json.loads((fake_model / "manifests" / "w2-h1-d0.05-fake-s0.json").read_text())
    scripted = json.loads((output / "manifests" / "w2-h1-d0.05-s0.json").read_text())
    assert manifest["sha256"] == scripted["sha256"]
    for r in runs:
        assert r["valid"], (r["method"], r["problems"])
        assert (r["llm"], r["llm_model"]) == ("fake", t8.FAKE_MODEL)
        result = json.loads(gzip.decompress((fake_model / "runs" / f"{r['method']}-{r['run_id']}.json.gz").read_bytes()))
        assert result["llm"] == config["llm"]
    requests = lines(fake_model / "requests.jsonl")
    assert len(requests) == 4 * 8
    assert all(r["llm"] == "fake" and r["outcome"] == "booked" for r in requests)
    assert all(r["model_usage"]["calls"] == sum(r["reasoning"].values()) for r in requests)
    calls = lines(fake_model / "model_calls.jsonl")
    assert len(calls) == sum(sum(r["reasoning"].values()) for r in requests)
    assert all(c["prompt_tokens"] > 0 and c["seconds"] >= 0.05 and c["retries"] == 0 for c in calls)
    assert {c["served_model"] for c in calls} == {t8.FAKE_MODEL}

    summary = (fake_model / "summary.md").read_text()
    assert "| method | C | policy | d | llm | valid / runs | agent errors |" in summary
    assert "| plain | 2 | hotspot:1 | 0.05 | fake | 1 / 1 | 0 |" in summary
    assert "| method | C | policy | d | llm | validates / req |" in summary
    with open(fake_model / "sweep.csv") as file:
        reader = csv.DictReader(file)
        assert reader.fieldnames[:6] == ["method", "workers", "policy", "reasoning_seconds", "llm", "llm_model"]
        assert "tokens_per_request" in reader.fieldnames and "llm_label" not in reader.fieldnames
        assert {row["llm"] for row in reader} == {"fake"}


def test_scripted_runs_record_no_model(output):
    """The default records no model: config, runs, requests and model calls as before."""

    assert "llm" not in json.loads((output / "config.json").read_text())
    assert not any("llm" in r for r in lines(output / "runs.jsonl"))
    assert not any("llm" in r or "model_usage" in r for r in lines(output / "requests.jsonl"))
    assert not any(set(c) & set(compare.MODEL_CALL_FIELDS) for c in lines(output / "model_calls.jsonl"))
    with open(output / "sweep.csv") as file:
        assert "llm" not in csv.DictReader(file).fieldnames


def test_resume_refuses_another_model(fake_model, output):
    before = (fake_model / "runs.jsonl").read_text()
    refused = runner(fake_model, "--resume")  # scripted on a fake-model output
    assert refused.returncode != 0
    assert f"was run with fake model {t8.FAKE_MODEL}, not the scripted model" in refused.stderr
    assert (fake_model / "runs.jsonl").read_text() == before

    before = (output / "runs.jsonl").read_text()
    refused = runner(output, "--resume", "--llm", "fake")
    assert refused.returncode != 0
    assert f"was run with the scripted model, not fake model {t8.FAKE_MODEL}" in refused.stderr
    assert (output / "runs.jsonl").read_text() == before


def test_summarize_keeps_models_apart(fake_model, output, tmp_path):
    runs = lines(output / "runs.jsonl") + lines(fake_model / "runs.jsonl")
    summary = compare.write_summary(runs, compare.read_requests([output, fake_model]), tmp_path)

    assert "| plain | 2 | hotspot:1 | 0.05 | scripted | 1 / 1 | 0 |" in summary
    assert "| plain | 2 | hotspot:1 | 0.05 | fake | 1 / 1 | 0 |" in summary
    with open(tmp_path / "sweep.csv") as file:
        rows = list(csv.DictReader(file))
    assert sorted(r["llm"] for r in rows if r["policy"] == "hotspot:1") == ["fake"] * 4 + ["scripted"] * 4


def test_matrix_and_keys_for_models(monkeypatch):
    for name in [k for k in os.environ if k.startswith("TASK8_LLM")] + ["OPENAI_API_KEY"]:
        monkeypatch.delenv(name, raising=False)

    assert "llm" not in compare.matrix(matrix_args())
    assert compare.matrix(matrix_args(llm="fake"))["llm"]["model"] == t8.FAKE_MODEL
    with pytest.raises(SystemExit, match="needs TASK8_LLM_MODEL"):
        compare.matrix(matrix_args(llm="real"))
    monkeypatch.setenv("TASK8_LLM_API_KEY", "key-a")
    real = compare.matrix(matrix_args(llm="real", llm_model="model-a", llm_base_url="http://model:8000/v1"))
    assert real["llm"]["backend"] == "real" and real["llm"]["model"] == "model-a"
    assert "key-a" not in json.dumps(real) and "model:8000" not in json.dumps(real)
    assert real["reasoning_seconds"] == [5.0]  # given
    # A real model without --reasoning-seconds: d = 0 (scripted and fake: 1).
    assert compare.matrix(matrix_args(llm="real", llm_model="m", reasoning_seconds=None))["reasoning_seconds"] == [0.0]
    assert compare.matrix(matrix_args(llm="fake", reasoning_seconds=None))["reasoning_seconds"] == [1.0]
    # The environment's TASK8_LLM when --llm is not given; the key reaches the method processes.
    monkeypatch.setenv("TASK8_LLM", "fake")
    assert compare.matrix(matrix_args())["llm"]["backend"] == "fake"
    env = compare.llm_environment(matrix_args(llm="real", llm_model="m", llm_base_url="http://model:8000/v1"))
    assert env == {"TASK8_LLM": "real", "TASK8_LLM_MODEL": "m", "TASK8_LLM_BASE_URL": "http://model:8000/v1",
                   "TASK8_LLM_API_KEY": "key-a"}
    assert compare.config_key(20, "hotspot:0.75", 5.0, 4, "fake") == "w20-h0.75-d5-fake"
    assert compare.config_key(20, "hotspot:0.75", 0.0, 3, "real") == "w20-h0.75-d0-c3-real"
