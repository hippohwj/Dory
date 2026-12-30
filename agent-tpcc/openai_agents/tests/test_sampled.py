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
  before its new turn, and the cache is dropped when the request ends; its
  model reads what dory-c2's does, so new order IDs and stock quantities of
  the same level cost no model call;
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


def cached(tools: FakeTools, monkeypatch: pytest.MonkeyPatch, place: Any) -> tuple[ta.PostgresCache, Any]:
    """postgres-cache over the fakes, as make_method makes it; place runs the order."""

    tools.install(monkeypatch)
    monkeypatch.setitem(ta.TOOLS, "place_order", place)
    monkeypatch.setattr(ta, "BASE_BACKOFF_SECONDS", 0.0)
    engine = create_engine("postgresql+psycopg://nobody@127.0.0.1:1/none")  # no SQL runs: never connects
    model = ta.CountedModel(ta.model_name(), observing=True)
    cache = sm.CachedModel(model, ta.LABEL.get, lambda r, a, k: ta.count("cache_hits"))
    return ta.PostgresCache(ta.build_observed(cache, engine), engine, cache), cache


def run_one(method: ta.Method) -> dict[str, Any]:
    async def go() -> dict[str, Any]:
        return await ta.run_request(method, request(), "a1", None)

    return asyncio.run(go())


def test_postgres_cache_answers_a_retry_from_the_request_s_cache(monkeypatch: pytest.MonkeyPatch,
                                                                 mock: None) -> None:
    tools = FakeTools()
    tries = []

    def conflict_once(session: Any, req: ta.Request, items: list[ta.OrderItem], call_id: Any = None) -> Any:
        tries.append(1)
        if len(tries) == 1:
            raise RuntimeError("could not serialize access due to concurrent update")
        return tools.place_order(session, req, items, call_id)

    method, cache = cached(tools, monkeypatch, conflict_once)
    record = run_one(method)
    assert record["status"] == "SUCCESS" and record["attempts"] == 2
    # Attempt 1: four calls, then the order's conflict. Attempt 2: those four from the cache, the reply anew.
    assert record["model_calls"] == 5 and record["cache_hits"] == 4
    assert [c["class"] for c in record["calls"]] == list(ta.C2_CALL_CLASSES)
    assert (cache.hits, cache.misses) == (4, 5) and "a1" not in cache._cache
    assert "3001" in record["reply"] and "{{" not in record["reply"]
    summary = ta.summarize("postgres-cache", "mock-tpcc", [record], 1.0,
                           argparse.Namespace(concurrency=1, k=1, skewness=0.0, max_inflight=1))
    assert summary["cache_hits"] == 4 and summary["total_retries"] == 1
    assert (summary["observing"], summary["replies_with_the_order_id"]) == ("c2", 1)


def test_postgres_cache_reads_what_dory_c2_reads(monkeypatch: pytest.MonkeyPatch, mock: None) -> None:
    """Between two attempts others placed orders (the latest order's ID, the next order's) and took stock whose
    level is the same: no model call is made again, and the reply names the order that committed. A stock level
    that changed costs the two calls after it."""

    for levels, calls, hits in ((80, 5, 5), (5, 7, 3)):
        tools = FakeTools()
        ids = iter((3001, 3007))
        latest: list[int] = []

        def place(session: Any, req: ta.Request, items: list[ta.OrderItem], call_id: Any = None) -> Any:
            order = next(ids)
            placed = tools.place_order(session, req, items, call_id) | {"order_id": order}
            req.new_order = {"order_id": order}
            return placed

        method, _ = cached(tools, monkeypatch, place)
        inner = method.run

        async def conflict_at_commit(req: ta.Request) -> Any:
            run = await inner(req)
            if not latest:
                latest.append(1)
                tools.QUANTITIES = {**tools.QUANTITIES, "medium": 25, "high": levels if levels == 5 else 61}
                order = tools.get_latest_order

                def later(session: Any, req: ta.Request) -> dict[str, Any]:
                    found = order(session, req)
                    found["order"]["order_id"] = 91
                    return found

                monkeypatch.setitem(ta.TOOLS, "get_latest_order", later)
                raise RuntimeError("could not serialize access due to read/write dependencies")
            return run

        monkeypatch.setattr(method, "run", conflict_at_commit)
        record = run_one(method)
        assert (record["status"], record["attempts"]) == ("SUCCESS", 2)
        assert (record["model_calls"], record["cache_hits"]) == (calls, hits)
        assert [args for name, args in tools.calls if name == "get_order_lines"] == [{"order_id": 77},
                                                                                     {"order_id": 91}]
        assert record["new_order"] == {"order_id": 3007} and "3007" in record["reply"]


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
    assert "TPCC_RETRY_TO_DEADLINE" not in env and "TPCC_POOL_SIZE" not in env
    wide = cross.parse_args(["agents", "postgres", "128/min", "--max-inflight", "256", "--retry-to-deadline"])
    env = cross.agent_env(wide, cross.Postgres())
    assert env["TPCC_RETRY_TO_DEADLINE"] == "1" and env["TPCC_POOL_SIZE"] == "256"
    plain = cross.parse_args(["point", "4/min", "200"])
    assert "TPCC_SAMPLED_LATENCY" not in cross.agent_env(plain, cross.Postgres())
    assert cross.model_part(plain) == {"model_seconds": 3.0}
    with pytest.raises(SystemExit):
        cross.parse_args(["point", "4/min", "200", "--sampled-latency", str(calibration) + ".missing"])


def test_the_eval_script_s_commands_are_cross_s(tmp_path: Path, calibration: Path) -> None:
    import os
    import shlex
    import subprocess

    script = Path(cross.__file__).resolve().parents[2] / "final-report" / "scripts" / "eval-tpcc-run.sh"

    def commands(database: str, point: str, rep: str = "1") -> list[list[str]]:
        env = {**os.environ, "PY": "echo", "CALIBRATION": str(calibration), "OUT": str(tmp_path / "out"),
               "REP": rep}
        done = subprocess.run(["bash", str(script), database, point], env=env, capture_output=True, text=True,
                              check=True)
        return [shlex.split(line)[1:] for line in done.stdout.splitlines() if line.endswith(str(tmp_path / "out"))]

    e3 = commands("pg", "e3")
    rates = (2, 4, 8, 16, 32, 64, 128, 256)
    assert [c[1] for c in e3] == [m for m in ("nocc", "postgres", "dory-c2") for _ in rates]
    for argv, n in zip(e3, rates * 3):
        args = cross.parse_args(argv)
        # 2 minutes, but at least 10 requests: max(2N, 10) at N a minute.
        assert args.rates == [pytest.approx(n / 60)] and args.seconds == max(2 * n, 10) * 60 // n
        assert (args.skewness, args.deadline, args.max_inflight, args.seed) == (1.5, 100.0, 512, 42)
        assert args.retry_to_deadline and n * args.deadline / 60 < args.max_inflight  # none waits its turn
        assert args.clients == 1
        assert args.sampled_latency == str(calibration)
    assert [cross.parse_args(c).seconds for c in e3[:8]] == [300, 150] + [120] * 6
    # E10's points take E3's window of the agent's rate: 2.5 minutes at 4 a minute, 5 at 2, 2 at 6.
    [occ] = commands("occ", "e10-T3", rep="3")
    args = cross.parse_args(occ)
    assert (args.agent_rate, args.oltp_rate, args.methods, args.seed) == (pytest.approx(0.1), 200.0,
                                                                         ["long-occ", "long-occ-cache"], 44)
    assert args.seconds == 120 and args.max_inflight == 48 and args.retry_to_deadline
    windows = {"e10-A1": 150, "e10-A2": 150, "e10-A3": 150, "e10-T1": 300, "e10-T3": 120}
    assert {p: cross.parse_args(commands("pg", p)[0]).seconds for p in windows} == windows
    [alone] = commands("2pl", "e10-oltp")
    args = cross.parse_args(alone)
    assert (args.rates, args.database, args.seconds) == ([100.0, 200.0, 300.0, 400.0], "2pl", 150)
    agents = [cross.parse_args(c) for c in commands("occ", "e10-agents")]
    assert [a.method for a in agents] == ["long-occ"] * 3 + ["long-occ-cache"] * 3
    assert [(a.rates, a.seconds) for a in agents] == [([pytest.approx(2 / 60)], 300), ([pytest.approx(4 / 60)], 150),
                                                      ([pytest.approx(6 / 60)], 120)] * 2
    assert all(a.retry_to_deadline and a.clients == 1 for a in agents)


def test_e3_s_warehouse_points(tmp_path: Path, calibration: Path) -> None:
    import os
    import shlex
    import subprocess

    script = Path(cross.__file__).resolve().parents[2] / "final-report" / "scripts" / "eval-tpcc-run.sh"
    py = tmp_path / "py"
    py.write_text('#!/bin/sh\necho "W=$CROSS_WAREHOUSES" "$@"\n')
    py.chmod(0o755)
    env = {**os.environ, "PY": str(py), "CALIBRATION": str(calibration), "REP": "1", "OUT": str(tmp_path / "out")}
    done = subprocess.run(["bash", str(script), "occ", "e3-w8"], env=env, capture_output=True, text=True,
                          check=True)
    lines = [shlex.split(line) for line in done.stdout.splitlines() if line.startswith("W=")]
    assert [line[0] for line in lines] == ["W=8", "W=8"]
    runs = [cross.parse_args(line[2:]) for line in lines]
    assert [a.method for a in runs] == ["long-occ", "long-occ-cache"]
    assert all(a.rates == [pytest.approx(32 / 60)] and a.seconds == 120 for a in runs)
    assert subprocess.run(["bash", str(script), "pg", "e3-wx"], env=env, capture_output=True).returncode != 0
    # Without OUT a warehouse count has a directory of its own.
    assert 'OUT=${OUT:-$HERE/../results/eval-e3-w$W$SK-$SET-r$REP}' in script.read_text()


def test_the_eval_script_s_skewness_names_its_sets(tmp_path: Path, calibration: Path) -> None:
    # Skewness 1.5 by default (0 until 2026-12-20): its sets are named -s1.5, so a set run at 0 is never
    # resumed at another skewness; at 0 the names are the earlier ones, and e10-oltp has no requests to skew.
    import os
    import shlex
    import subprocess

    script = Path(cross.__file__).resolve().parents[2] / "final-report" / "scripts" / "eval-tpcc-run.sh"
    text = script.read_text()
    assert 'case "$SKEWNESS" in 0 | 0.0) SK= ;; *) SK=-s$SKEWNESS ;; esac' in text
    assert ('elif [ "$EXPERIMENT" = e10-oltp ] || [ "$EXPERIMENT" = e10-oltp-limit ]; '
            'then OUT=${OUT:-$HERE/../results/eval-$EXPERIMENT-$SET-r$REP}') in text
    assert 'else OUT=${OUT:-$HERE/../results/eval-$EXPERIMENT$SK-$SET-r$REP}; fi' in text

    def skewness(point: str, **env: str) -> list[float]:
        environ = {k: v for k, v in os.environ.items() if k != "SKEWNESS"}
        environ.update(PY="echo", CALIBRATION=str(calibration), REP="1", OUT=str(tmp_path / "out"),
                       E3_RATES="4/min", **env)
        done = subprocess.run(["bash", str(script), "occ", point], env=environ, capture_output=True, text=True,
                              check=True)
        lines = [shlex.split(line)[1:] for line in done.stdout.splitlines() if line.endswith(str(tmp_path / "out"))]
        assert lines
        return [cross.parse_args(a).skewness for a in lines]

    assert skewness("e3") == [1.5, 1.5] and skewness("e10-A1") == [1.5] and skewness("e3-w4") == [1.5, 1.5]
    assert skewness("e3", SKEWNESS="0") == [0.0, 0.0]


def test_a_sampled_line_s_config_has_no_mock_seconds(tmp_path: Path, calibration: Path) -> None:
    args = cross.parse_args(["agents", "nocc", "4/min", "--sampled-latency", str(calibration),
                             "--out", str(tmp_path / "o")])
    out = cross.output(args)
    [config] = [json.loads(line) for line in (out / "config.jsonl").read_text().splitlines()]
    assert config["model_seconds"] is None and config["sampled_latency"] == str(calibration)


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
    # The client's name is the mock's; the summary names what answered the calls.
    sampled = summary["sampled"]
    assert summary["model"] == "sampled-latency:" + ",".join(sampled["served_models"] or [sampled["model"]])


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


def test_a_dory_run_is_cancelled_at_the_request_s_deadline() -> None:
    """The deadline counts from the arrival, so a run that began late is cancelled there; one that ends before is not."""

    class Runner:
        def __init__(self, seconds: float) -> None:
            self.seconds, self.cancelled = seconds, []  # type: ignore[var-annotated]

        def cancel(self, workflow_id: str) -> None:
            self.cancelled.append((workflow_id, ta.time.perf_counter()))

        async def run(self, *args: Any, workflow_id: str, **kwargs: Any) -> Any:
            end = ta.time.perf_counter() + self.seconds
            while ta.time.perf_counter() < end:
                if self.cancelled:
                    raise RuntimeError("CANCELLED")
                await asyncio.sleep(0.01)
            raise RuntimeError("some other failure")

    async def go(runner: Runner) -> tuple[dict[str, Any], float]:
        deadline = ta.time.perf_counter() + 0.2
        ta.REQUEST_DEADLINE.set(deadline)
        return await ta.Dory(None, runner, "dory-c2").execute(request(), "a1"), deadline

    late = Runner(5.0)
    record, deadline = asyncio.run(go(late))
    assert [w for w, _ in late.cancelled] == [record["workflow_id"]]
    assert 0 <= late.cancelled[0][1] - deadline < 1.0
    assert record["status"] == "FAILED" and record["timed_out"] is True

    early = Runner(0.0)
    record, _ = asyncio.run(go(early))
    ta.time.sleep(0.4)  # past the deadline: the timer was cancelled with the run's end
    assert early.cancelled == [] and record["timed_out"] is False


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
