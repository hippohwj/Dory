"""
tpcc_agents.py's and cross.py's sampled latencies, calibration records and
Long-OCC + Cache, without a database (the tools' SQL is test_tpcc_agents'
fakes):

- a request's five model calls are the five classes, in turn order;
- with a sampler each call is held to the latency drawn for its class, the
  same for the same request label and seed;
- compared with the mock (as with a real model), the mock agrees with itself;
- postgres-cache answers an attempt's unchanged model requests from the
  request's cache: a failed first attempt costs the second no model call
  before its new turn, and the cache is dropped when the request ends;
- cross.py's long-occ-cache line and --sampled-latency.

From agent-tpcc/:
    PYTHONPATH=../dory-openai-agents:../dory-core:../toolspec python -m pytest -q openai_agents/tests
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cross  # noqa: E402
import tpcc_agents as ta  # noqa: E402
from test_tpcc_agents import HOME, FakeTools  # noqa: E402

sm = ta.sm
SECONDS = {"get_latest_order": [0.01, 0.02], "get_order_lines": [0.03, 0.04], "inspect_items": [0.05, 0.06],
           "place_new_order": [0.07, 0.08], "reply": [0.09, 0.1]}


@pytest.fixture
def mock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOCK_LLM", "1")
    monkeypatch.setenv("MOCK_LLM_DELAY", "0")
    monkeypatch.setenv("MOCK_WAREHOUSES", "20")


@pytest.fixture
def calibration(tmp_path: Path) -> Path:
    calls = [{"class": c, "model_seconds": s, "prompt_tokens": 2000, "cached_tokens": 0, "completion_tokens": 80}
             for c, seconds in SECONDS.items() for s in seconds]
    calls += [{**c, "class": "c2/" + c["class"]} for c in calls]
    classes = list(ta.CALL_CLASSES + ta.C2_CALL_CLASSES)
    data = sm.build(calls, "tpcc", "gpt-4o", "class", "model_seconds", ["2026-12-19"], classes=classes)
    path = tmp_path / "calibration.json"
    path.write_text(json.dumps(data))
    return path


def request() -> ta.Request:
    return ta.Request(warehouse_id=HOME, district_id=1, customer_id=132)


def attempt(method: ta.Retried, label: str) -> tuple[Counter[str], list[dict[str, Any]]]:
    async def go() -> tuple[Counter[str], list[dict[str, Any]]]:
        counts: Counter[str] = Counter()
        calls: list[dict[str, Any]] = []
        ta.COUNTS.set(counts)
        ta.LABEL.set(label)
        ta.CALLS.set(calls)
        await method.attempt(request())
        return counts, calls

    return asyncio.run(go())


def test_a_request_s_calls_are_the_five_classes(monkeypatch: pytest.MonkeyPatch, mock: None) -> None:
    FakeTools().install(monkeypatch)
    counts, calls = attempt(ta.NoCC(ta.build(ta.CountedModel(ta.model_name()), None)), "a1")
    assert [c["class"] for c in calls] == list(ta.CALL_CLASSES)
    assert counts["model_calls"] == 5
    assert all("sampled_seconds" not in c and c["seconds"] >= c["model_seconds"] for c in calls)
    assert ta.call_class("start") == "get_latest_order"


def test_dory_c2_s_calls_are_classes_of_their_own(monkeypatch: pytest.MonkeyPatch, mock: None) -> None:
    import toolspec

    FakeTools().install(monkeypatch)
    model = ta.CountedModel(ta.model_name(), observing=True)
    method = ta.NoCC(ta.build_observed(model, None))

    async def go() -> list[dict[str, Any]]:
        calls: list[dict[str, Any]] = []
        ta.COUNTS.set(Counter())
        ta.CALLS.set(calls)
        with toolspec.request_environment():
            await method.attempt(request())
        return calls

    assert [c["class"] for c in asyncio.run(go())] == list(ta.C2_CALL_CLASSES)


def test_sampled_latency_is_the_label_s_draw(monkeypatch: pytest.MonkeyPatch, mock: None, calibration: Path) -> None:
    FakeTools().install(monkeypatch)
    loaded = sm.load(calibration)

    def draws(sampler: Any, label: str) -> list[tuple[str, float, int]]:
        model = ta.CountedModel(ta.model_name(), sampler=sampler)
        _, calls = attempt(ta.NoCC(ta.build(model, None)), label)
        for c in calls:
            assert c["sampled_seconds"] in SECONDS[c["class"]]
            assert c["seconds"] >= c["sampled_seconds"]  # held to the draw; the mock answers at once
        return [(c["class"], c["sampled_seconds"], c["sampled_n"]) for c in calls]

    sampler = sm.Sampler(loaded, 7)
    first = draws(sampler, "a1")
    assert [n for _, _, n in first] == [0] * 5
    assert [n for _, _, n in draws(sampler, "a1")] == [1] * 5  # the label's second attempt draws again
    assert draws(sm.Sampler(loaded, 7), "a1") == first  # another method, the same arrival
    assert [n for _, _, n in draws(sampler, "a2")] == [0] * 5


def test_compared_with_the_mock_it_agrees(monkeypatch: pytest.MonkeyPatch, mock: None) -> None:
    FakeTools().install(monkeypatch)
    model = ta.CountedModel(ta.model_name())
    model.real = True  # as with a real model: the mock answers each request again, to compare
    _, calls = attempt(ta.NoCC(ta.build(model, None)), "a1")
    assert [(c["agreed"], c["exact"]) for c in calls] == [(True, True)] * 5


def test_postgres_cache_answers_a_retry_from_the_request_s_cache(monkeypatch: pytest.MonkeyPatch,
                                                                 mock: None) -> None:
    tools = FakeTools()
    tools.install(monkeypatch)
    placed = tools.place_order
    tries = []

    def conflict_once(session: Any, req: ta.Request, items: list[ta.OrderItem], call_id: Any = None) -> Any:
        tries.append(1)
        if len(tries) == 1:
            raise RuntimeError("could not serialize access due to concurrent update")
        return placed(session, req, items, call_id)

    monkeypatch.setitem(ta.TOOLS, "place_new_order", conflict_once)
    monkeypatch.setattr(ta, "BASE_BACKOFF_SECONDS", 0.0)
    engine = create_engine("postgresql+psycopg://nobody@127.0.0.1:1/none")  # no SQL runs: never connects
    cache = sm.CachedModel(ta.CountedModel(ta.model_name()), ta.LABEL.get, lambda r, a, k: ta.count("cache_hits"))
    method = ta.PostgresCache(ta.build(cache, engine), engine, cache)

    async def go() -> dict[str, Any]:
        return await ta.run_request(method, request(), "a1", None)

    record = asyncio.run(go())
    assert record["status"] == "SUCCESS" and record["attempts"] == 2
    # Attempt 1: four calls, then the order's conflict. Attempt 2: those four from the cache, the reply anew.
    assert record["model_calls"] == 5 and record["cache_hits"] == 4
    assert [c["class"] for c in record["calls"]] == list(ta.CALL_CLASSES)
    assert (cache.hits, cache.misses) == (4, 5) and "a1" not in cache._cache
    summary = ta.summarize("postgres-cache", "mock-tpcc", [record], 1.0,
                           argparse.Namespace(concurrency=1, k=1, skewness=0.0, max_inflight=1))
    assert summary["cache_hits"] == 4 and summary["total_retries"] == 1


def test_the_cross_runs_long_occ_cache_on_occ(monkeypatch: pytest.MonkeyPatch, calibration: Path) -> None:
    monkeypatch.setenv("CROSS_MSSQL_URL", "mssql+pyodbc://dory:secret@127.0.0.1:51434/whatever?driver=X")
    assert cross.database_of("long-occ-cache").kind == "occ"
    args = cross.parse_args(["point", "4/min", "200", "long-occ-cache", "dory-c2",
                             "--sampled-latency", str(calibration), "--seed", "3"])
    command = cross.agent_command(args, "long-occ-cache", args.agent_rate, Path("out"), "x")
    assert command[command.index("--method") + 1] == "postgres-cache"
    assert command[command.index("--seed") + 1] == "3"
    env = cross.agent_env(args, cross.Postgres())
    assert env["TPCC_SAMPLED_LATENCY"] == str(calibration.resolve()) and env["MOCK_LLM_DELAY"] == "0"
    part = cross.model_part(args)
    assert part["model_seconds"] is None
    assert part["sampled_latency"]["sha256"] == hashlib.sha256(calibration.read_bytes()).hexdigest()
    plain = cross.parse_args(["point", "4/min", "200"])
    assert "TPCC_SAMPLED_LATENCY" not in cross.agent_env(plain, cross.Postgres())
    assert cross.model_part(plain) == {"model_seconds": 3.0}
    with pytest.raises(SystemExit):
        cross.parse_args(["point", "4/min", "200", "--sampled-latency", str(calibration) + ".missing"])


def test_the_eval_script_s_commands_are_cross_s(tmp_path: Path, calibration: Path) -> None:
    import os
    import shlex
    import subprocess

    script = Path(cross.__file__).resolve().parent / "eval_run.sh"

    def commands(database: str, point: str, rep: str = "1") -> list[list[str]]:
        env = {**os.environ, "PY": "echo", "CALIBRATION": str(calibration), "OUT": str(tmp_path / "out"),
               "REP": rep}
        done = subprocess.run(["bash", str(script), database, point], env=env, capture_output=True, text=True,
                              check=True)
        return [shlex.split(line)[1:] for line in done.stdout.splitlines() if line.endswith(str(tmp_path / "out"))]

    e3 = commands("pg", "e3")
    rates = (2, 4, 8, 16, 32, 64)
    assert [c[1] for c in e3] == [m for m in ("nocc", "postgres", "dory-c2") for _ in rates]
    for argv, n in zip(e3, rates * 3):
        args = cross.parse_args(argv)
        # 2 minutes, but at least 10 requests: max(2N, 10) at N a minute.
        assert args.rates == [pytest.approx(n / 60)] and args.seconds == max(2 * n, 10) * 60 // n
        assert (args.skewness, args.deadline, args.max_inflight, args.seed) == (0.0, 100.0, 48, 42)
        assert args.sampled_latency == str(calibration)
    assert [cross.parse_args(c).seconds for c in e3[:6]] == [300, 150, 120, 120, 120, 120]
    [occ] = commands("occ", "e10-T3", rep="3")
    args = cross.parse_args(occ)
    assert (args.agent_rate, args.oltp_rate, args.methods, args.seed) == (pytest.approx(0.1), 200.0,
                                                                         ["long-occ", "long-occ-cache"], 44)
    [alone] = commands("2pl", "e10-oltp")
    args = cross.parse_args(alone)
    assert (args.rates, args.database, args.seconds) == ([100.0, 200.0, 300.0, 400.0], "2pl", 300)
    assert [cross.parse_args(c).rates for c in commands("occ", "e10-agents")] == [
        pytest.approx([2 / 60, 4 / 60, 6 / 60])] * 2
    assert {cross.parse_args(c).seconds for c in commands("occ", "e10-agents") + [occ]} == {300}


def test_a_request_s_calls_add_up(monkeypatch: pytest.MonkeyPatch, mock: None, calibration: Path) -> None:
    FakeTools().install(monkeypatch)
    monkeypatch.setattr(ta, "SAMPLER", sm.Sampler(sm.load(calibration), 1))
    model = ta.CountedModel(ta.model_name(), sampler=ta.SAMPLER)
    record = asyncio.run(ta.run_request(ta.NoCC(ta.build(model, None)), request(), "a9", None))
    usage = record["model_usage"]
    assert usage["calls"] == 5 and usage["errors"] == 0
    assert usage["sampled_seconds"] == pytest.approx(sum(c["sampled_seconds"] for c in record["calls"]))
    assert usage["seconds"] >= usage["sampled_seconds"]
    cost = record["model_cost"]
    assert cost["calls"] == 5 and cost["prompt_tokens"] == 5 * 2000 and cost["completion_tokens"] == 5 * 80
    summary = ta.summarize("nocc", "mock-tpcc", [record, record], 1.0,
                           argparse.Namespace(concurrency=1, k=2, skewness=0.0, max_inflight=1))
    assert summary["model_cost"]["calls"] == 10 and summary["model_usage"]["calls"] == 10


def test_a_real_model_s_client_records_every_request(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("MOCK_LLM", "0")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:1/v1")
    exchanges = sm.Exchanges(tmp_path / "x.jsonl")
    monkeypatch.setattr(ta, "EXCHANGES", exchanges)
    monkeypatch.setattr(ta, "LLM_CAP", sm.Cap(7))
    client = ta.create_client()
    transport = client._client._transport  # the httpx client's
    assert isinstance(transport, sm.Recorder) and transport.exchanges is exchanges and transport.cap.limit == 7
    exchanges.close()


def slow_calibration(tmp_path: Path, seconds: float) -> Path:
    calls = [{"class": c, "model_seconds": seconds, "prompt_tokens": 2000, "cached_tokens": 0, "completion_tokens": 80}
             for c in ta.CALL_CLASSES]
    data = sm.build(calls, "tpcc", "gpt-4o", "class", "model_seconds", ["2026-12-20"], classes=list(ta.CALL_CLASSES))
    path = tmp_path / "slow.json"
    path.write_text(json.dumps(data))
    return path


def test_a_model_call_after_the_deadline_is_not_made(monkeypatch: pytest.MonkeyPatch, mock: None) -> None:
    """The request's deadline counts from its arrival for every method's model calls, Dory's too."""

    FakeTools().install(monkeypatch)
    model = ta.CountedModel(ta.model_name())

    async def go() -> list[dict[str, Any]]:
        calls: list[dict[str, Any]] = []
        ta.CALLS.set(calls)
        ta.LABEL.set("a1")
        ta.REQUEST_DEADLINE.set(ta.time.perf_counter() - 1.0)
        with pytest.raises(ta.DeadlineExceeded, match="before this model call"):
            await ta.NoCC(ta.build(model, None)).attempt(request())
        return calls

    calls = asyncio.run(go())
    assert len(calls) == 1 and calls[0]["error"] == "DeadlineExceeded" and "model_seconds" not in calls[0]


def test_a_model_call_ends_at_the_deadline(monkeypatch: pytest.MonkeyPatch, mock: None, tmp_path: Path) -> None:
    FakeTools().install(monkeypatch)
    model = ta.CountedModel(ta.model_name(), sampler=sm.Sampler(sm.load(slow_calibration(tmp_path, 5.0)), 1))

    async def go() -> float:
        ta.CALLS.set([])
        ta.LABEL.set("a1")
        begin = ta.time.perf_counter()
        ta.REQUEST_DEADLINE.set(begin + 0.2)
        with pytest.raises(ta.DeadlineExceeded, match="while the model answered"):
            await ta.NoCC(ta.build(model, None)).attempt(request())
        return ta.time.perf_counter() - begin

    assert 0.2 <= asyncio.run(go()) < 2.0  # held to the deadline, not to the 5 s draw


def test_dory_starts_no_run_past_the_deadline() -> None:
    class Runner:
        async def run(self, *args: Any, **kwargs: Any) -> Any:
            raise AssertionError("no run past the deadline")

    async def go() -> dict[str, Any]:
        ta.REQUEST_DEADLINE.set(ta.time.perf_counter() - 0.5)
        return await ta.Dory(None, Runner(), "dory-c2").execute(request(), "a1")

    record = asyncio.run(go())
    assert record["status"] == "FAILED" and record["timed_out"] is True
    assert record["error_type"] == "DeadlineExceeded"


def test_a_dory_failure_past_the_deadline_is_a_timeout() -> None:
    class Runner:
        async def run(self, *args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("WORKFLOW_ERROR: a compute step failed")

    async def go(left: float) -> dict[str, Any]:
        ta.REQUEST_DEADLINE.set(ta.time.perf_counter() + left)
        return await ta.Dory(None, Runner(), "dory-c2").execute(request(), "a1")

    assert asyncio.run(go(60.0))["timed_out"] is False

    class Late(Runner):
        async def run(self, *args: Any, **kwargs: Any) -> Any:
            await asyncio.sleep(0.05)
            raise RuntimeError("WORKFLOW_ERROR: a compute step failed")

    async def late() -> dict[str, Any]:
        ta.REQUEST_DEADLINE.set(ta.time.perf_counter() + 0.01)
        return await ta.Dory(None, Late(), "dory-c2").execute(request(), "a1")

    assert asyncio.run(late())["timed_out"] is True
