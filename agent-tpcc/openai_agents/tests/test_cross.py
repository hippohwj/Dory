"""
cross.py's reading of go-tpc-open and of the agent's runs, and the agent's
--deadline, without a database.

From agent-tpcc/:
    PYTHONPATH=../dory-openai-agents:../dory-core:../toolspec python -m pytest -q openai_agents/tests
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cross  # noqa: E402
import tpcc_agents as ta  # noqa: E402

GOTPC = """\
[Current] NEW_ORDER - Takes(s): 1.0, Count: 45, TPM: 2700.0, Sum(ms): 90.0, Avg(ms): 2.0, 50th(ms): 2.1, \
90th(ms): 3.1, 95th(ms): 3.1, 99th(ms): 4.2, 99.9th(ms): 4.2, Max(ms): 4.2
[Current] OPEN_LOOP - Takes(s): 1.0, Arrived: 100, Started: 100, Queue: 0, Running: 1, Lag max(ms): 1.1
[Current] OPEN_LOOP - Takes(s): 1.0, Arrived: 100, Started: 90, Queue: 10, Running: 4, Lag max(ms): 0.9
Finished
[Summary] NEW_ORDER - Takes(s): 2.0, Count: 90, TPM: 2700.0, Sum(ms): 180.0, Avg(ms): 2.0, 50th(ms): 2.1, \
90th(ms): 3.1, 95th(ms): 3.1, 99th(ms): 4.2, 99.9th(ms): 4.2, Max(ms): 4.2
[Summary] NEW_ORDER_ERR - Takes(s): 2.0, Count: 1, TPM: 30.0, Sum(ms): 0.0, Avg(ms): 0.8, 50th(ms): 1.0, \
90th(ms): 1.0, 95th(ms): 1.0, 99th(ms): 1.0, 99.9th(ms): 1.0, Max(ms): 1.0
[Summary] PAYMENT - Takes(s): 2.0, Count: 99, TPM: 2970.0, Sum(ms): 99.0, Avg(ms): 1.0, 50th(ms): 1.0, \
90th(ms): 1.6, 95th(ms): 1.6, 99th(ms): 2.1, 99.9th(ms): 2.1, Max(ms): 2.1
tpmC: 2700.0, tpmTotal: 5700.0, efficiency: 1049.8%
[Summary] QUEUE_WAIT - Takes(s): 2.0, Count: 190, TPM: 5700.0, Sum(ms): 950.0, Avg(ms): 5.0, 50th(ms): 0.6, \
90th(ms): 20.0, 95th(ms): 30.0, 99th(ms): 40.0, 99.9th(ms): 41.0, Max(ms): 41.0
[Summary] RESPONSE - Takes(s): 2.0, Count: 188, TPM: 5640.0, Sum(ms): 1316.0, Avg(ms): 7.0, 50th(ms): 3.0, \
90th(ms): 25.0, 95th(ms): 33.5, 99th(ms): 44.0, 99.9th(ms): 45.0, Max(ms): 45.0
[Summary] RESPONSE_ERR - Takes(s): 2.0, Count: 1, TPM: 30.0, Sum(ms): 1.0, Avg(ms): 1.0, 50th(ms): 1.0, \
90th(ms): 1.0, 95th(ms): 1.0, 99th(ms): 1.0, 99.9th(ms): 1.0, Max(ms): 1.0
[Summary] OPEN_LOOP - Takes(s): 2.0, Rate: 100.0, Arrived: 200, Started: 190, Done: 189, Unfinished: 10, \
Lag max(ms): 1.1
"""


def test_a_go_tpc_open_run_is_read_from_its_lines() -> None:
    line = cross.oltp_line(100.0, 32, 2, cross.parse_gotpc(GOTPC))
    assert (line["arrived"], line["done"], line["unfinished"], line["errors"]) == (200, 189, 10, 1)
    assert line["done_per_second"] == 94.5 and line["done_share"] == 0.945
    assert line["response_ms"] == {"avg_ms": 7.0, "95th_ms": 33.5, "99th_ms": 44.0, "max_ms": 45.0}
    assert line["queue_max"] == 10 and line["queue_last"] == 10 and line["lag_max_ms"] == 1.1
    assert line["tpmC"] == 2700.0 and line["tpmTotal"] == 5700.0
    assert line["kinds"] == {"NEW_ORDER": 90, "NEW_ORDER_ERR": 1, "PAYMENT": 99}


def record(arrival: int, finished: float, status: str = "SUCCESS", calls: int = 5, **extra: Any) -> dict[str, Any]:
    return {"arrival_id": arrival, "status": status, "scheduled_s": finished - 15.0, "finished_s": finished,
            "end_to_end_latency_s": 15.0, "model_calls": calls, **extra}


def test_an_agent_run_counts_what_ended_in_the_window() -> None:
    summary = {"model_calls_per_request": 5.5, "open_loop": {
        "arrival_rate_target": 0.1, "measurement_duration_s": 60, "planned_arrivals": 6, "submitted_arrivals": 6,
        "missed_arrivals": 0, "dispatch_lag_seconds": {"max": 0.002}, "peak_active_in_window": 2,
        "drain_seconds": 40.0}}
    records = [record(0, 15.0), record(1, 25.0), record(2, 35.0, "FAILED", 9, timed_out=True),
               record(3, 45.0), record(4, 66.0), record(5, 100.0, "FAILED", 12, timed_out=True)]
    line = cross.agent_line(summary, records)
    assert line["offered_per_min"] == 6.0
    assert line["completed_per_min"] == 4.0 and line["succeeded_per_min"] == 3.0  # four ended by 60 s, three placed
    assert (line["succeeded"], line["failed"], line["timed_out"]) == (4, 2, 2)
    assert line["model_calls_per_success"] == 8.0  # (5 + 5 + 9 + 5) calls of the four that ended, three placed
    assert line["latency_s"] == {"avg": 15.0, "p95": 15.0}


def test_the_summary_has_a_table_a_load(tmp_path: Path) -> None:
    usage = {"client_cores": 1.1, "db_cores": None, "machine_busy": 0.5}
    (tmp_path / "oltp.jsonl").write_text(json.dumps(
        {**cross.oltp_line(100.0, 32, 2, cross.parse_gotpc(GOTPC)), "usage": usage}) + "\n")
    text = cross.summary_md(tmp_path)
    assert "| pg | 100 | 32 | 94.5 | 94.50% | 1 (0) | 10 | 0 | 7.0 / 33.5 | 10 | 1.1 | None | 50% |" in text
    assert "agent" not in text


def test_retries_are_counted_apart_from_the_kinds() -> None:
    retry = ("[Summary] RETRY  - Takes(s): 2.0, Count: 7, TPM: 210.0, Sum(ms): 7.0, Avg(ms): 1.0, 50th(ms): 1.0, "
             "90th(ms): 1.0, 95th(ms): 1.0, 99th(ms): 1.0, 99.9th(ms): 1.0, Max(ms): 1.0\n")
    line = cross.oltp_line(100.0, 32, 2, cross.parse_gotpc(GOTPC + retry))
    assert line["retries"] == 7 and "RETRY" not in line["kinds"]
    assert cross.oltp_line(100.0, 32, 2, cross.parse_gotpc(GOTPC))["retries"] == 0


def test_timeouts_are_errors_counted_apart_from_the_kinds() -> None:
    timeout = ("[Summary] TIMEOUT - Takes(s): 2.0, Count: 1, TPM: 30.0, Sum(ms): 1000.0, Avg(ms): 1000.0, "
               "50th(ms): 1000.0, 90th(ms): 1000.0, 95th(ms): 1000.0, 99th(ms): 1000.0, 99.9th(ms): 1000.0, "
               "Max(ms): 1000.0\n")
    line = cross.oltp_line(100.0, 32, 2, cross.parse_gotpc(GOTPC + timeout), 1.0)
    assert (line["timeouts"], line["errors"], line["txn_timeout_s"]) == (1, 1, 1.0) and "TIMEOUT" not in line["kinds"]
    assert line["committed_share"] == 0.94  # (189 done - 1 error) of 200 arrived


def test_an_agent_rate_may_be_given_a_minute() -> None:
    assert cross.agent_rate("4/min") == 4 / 60 and cross.agent_rate("0.25") == 0.25
    assert cross.parse_args(["point", "1/min", "1200", "long-2pl"]).agent_rate == 1 / 60
    assert cross.parse_args(["agents", "long-occ", "1/min", "6/min"]).rates == [1 / 60, 6 / 60]


def test_the_agent_gets_its_rate_in_full_and_plans_rate_times_duration() -> None:
    args = cross.parse_args(["agents", "dory", "2/min"])
    command = cross.agent_command(args, "dory", args.rates[0], Path("out"), "x")
    rate = float(command[command.index("--arrival-rate") + 1])
    assert abs(rate - 1 / 30) < 1e-12
    for per_min in range(1, 7):
        assert ta.math.floor(float(f"{per_min / 60:.12g}") * 300 + 1e-6) == per_min * 5


def test_the_sql_server_lines_run_the_long_transaction_there(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CROSS_MSSQL_URL", "mssql+pyodbc://dory:secret@127.0.0.1:51434/whatever?driver=X")
    two, occ = cross.database_of("long-2pl"), cross.database_of("long-occ")
    assert (two.kind, two.database, occ.kind, occ.database) == ("2pl", "tpcc_cross_2pl", "occ", "tpcc_cross_occ")
    assert cross.database_of("dory").kind == "pg"
    args = cross.parse_args(["agents", "long-2pl", "4/min"])
    command = cross.agent_command(args, "long-2pl", args.rates[0], Path("out"), "x")
    assert command[command.index("--method") + 1] == "postgres"
    assert "/tpcc_cross_2pl?" in two.agent_url() and "secret" in two.agent_url()
    run = cross.go_tpc_run(two, 1200, 32, 300)
    assert run[run.index("-d") + 1] == "mssql" and run[run.index("-D") + 1] == "tpcc_cross_2pl"
    assert run[run.index("--isolation") + 1] == "6" and run[run.index("--retries") + 1] == "3"  # SERIALIZABLE
    assert run[run.index("-U") + 1] == "dory"
    assert "secret" not in " ".join(run) and two.go_tpc_env()["GO_TPC_PASSWORD"] == "secret"
    run = cross.go_tpc_run(occ, 1200, 32, 300)  # the session's level; the views read WITH (SERIALIZABLE)
    assert run[run.index("--isolation") + 1] == "2" and run[run.index("-P") + 1] == "51434"
    assert run[run.index("-U") + 1] == "dory" and occ.go_tpc_env()["GO_TPC_PASSWORD"] == "secret"
    pg = cross.go_tpc_run(cross.Postgres(), 1200, 32, 300)
    assert pg[pg.index("--isolation") + 1] == "6" and pg[pg.index("--retries") + 1] == "3"  # SERIALIZABLE too


def test_every_go_tpc_transaction_has_a_time_limit() -> None:
    pg = cross.go_tpc_run(cross.Postgres(), 1200, 32, 300)
    assert pg[pg.index("--txn-timeout") + 1] == "1000ms"
    assert "--txn-timeout" not in cross.go_tpc_run(cross.Postgres(), 1200, 32, 300, 0)
    assert cross.parse_args(["point", "4/min", "1200"]).txn_timeout == 1.0
    assert cross.parse_args(["oltp", "100", "--txn-timeout", "0.5"]).txn_timeout == 0.5


def test_the_commands_take_their_settings() -> None:
    args = cross.parse_args(["agents", "dory", "0.25", "1"])
    assert (args.method, args.rates, args.seconds, args.skewness, args.deadline) == ("dory", [0.25, 1.0], 300, 1.5,
                                                                                     100.0)
    args = cross.parse_args(["oltp", "200", "400"])
    assert (args.rates, args.threads, args.seconds) == ([200.0, 400.0], 32, 120)
    with pytest.raises(SystemExit):
        cross.parse_args(["oltp", "0"])


class Slow(ta.Retried):
    name = "slow"

    def __init__(self, seconds: float, error: bool = False) -> None:
        self.seconds, self.error, self.calls = seconds, error, 0

    async def attempt(self, req: ta.Request) -> Any:
        self.calls += 1
        await asyncio.sleep(self.seconds)
        if self.error:
            raise RuntimeError("conflict")
        req.order_created = True


def run_with_deadline(method: ta.Retried, seconds: float) -> dict[str, Any]:
    async def go() -> dict[str, Any]:
        token = ta.REQUEST_DEADLINE.set(time.perf_counter() + seconds)
        try:
            return await method.execute(ta.Request(warehouse_id=1, district_id=1, customer_id=1), "x")
        finally:
            ta.REQUEST_DEADLINE.reset(token)

    return asyncio.run(go())


def test_a_baseline_attempt_is_cut_at_the_requests_deadline() -> None:
    record = run_with_deadline(Slow(5.0), 0.2)
    assert record["status"] == "FAILED" and record["timed_out"] and record["attempts"] == 1


def test_a_baseline_starts_no_attempt_after_the_deadline() -> None:
    method = Slow(0.05, error=True)  # fails at once; the backoff (1 s) is cut to the deadline
    begin = time.perf_counter()
    record = run_with_deadline(method, 0.3)
    assert time.perf_counter() - begin < 0.6
    assert record["status"] == "FAILED" and record["timed_out"] and method.calls == 1
    assert record["error_type"] == "DeadlineExceeded"


def test_retry_to_deadline_tries_a_request_until_then(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ta, "BASE_BACKOFF_SECONDS", 0.0)
    method = Slow(0.01, error=True)
    record = run_with_deadline(method, 0.3)
    assert method.calls == ta.MAX_RETRIES + 1 and not record["timed_out"]  # his rule: up to 3 retries
    monkeypatch.setattr(ta, "RETRY_TO_DEADLINE", True)
    method = Slow(0.01, error=True)
    record = run_with_deadline(method, 0.3)
    assert method.calls > ta.MAX_RETRIES + 1 and record["timed_out"]


def test_task_8_s_waits_before_a_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    def waits(**env: str) -> dict[str, Any]:
        code = ("import json, tpcc_agents as ta; print(json.dumps([ta.BASE_BACKOFF_SECONDS, ta.BACKOFF_RATE, "
                "ta.MAX_BACKOFF_SECONDS, str(ta.AGENT_TIMEOUT)]))")
        path = os.pathsep.join([str(Path(ta.__file__).parent), *sys.path])
        out = subprocess.run([sys.executable, "-c", code], env={**os.environ, "PYTHONPATH": path, **env},
                             check=True, capture_output=True, text=True).stdout
        return json.loads(out.splitlines()[-1])

    assert waits(TPCC_TASK8_RETRIES="") == [1.0, 2.0, 8.0, "180.0"]
    first, rate, longest, limit = waits(TPCC_TASK8_RETRIES="1")
    task8 = (Path(ta.__file__).parents[2] / "tau-bench/src/premise_bench/task8_openai_agents.py").read_text()
    assert f"RETRY_INITIAL_SECONDS = {first}\n" in task8
    assert f"RETRY_BACKOFF = {rate}\n" in task8 and f"RETRY_MAX_SECONDS = {longest}\n" in task8
    assert limit == "inf"

    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        if len(slept) == 25:
            raise asyncio.CancelledError

    for name, value in (("BASE_BACKOFF_SECONDS", first), ("BACKOFF_RATE", rate), ("MAX_BACKOFF_SECONDS", longest),
                        ("AGENT_TIMEOUT", float("inf")), ("RETRY_TO_DEADLINE", True)):
        monkeypatch.setattr(ta, name, value)
    monkeypatch.setattr(ta.asyncio, "sleep", sleep)

    class Fails(ta.Retried):
        async def attempt(self, req: ta.Request) -> Any:
            raise RuntimeError("no")

    with pytest.raises(asyncio.CancelledError):
        run_with_deadline(Fails(), 60.0)
    assert slept == [min(0.001 * 1.5 ** n, 2.0) for n in range(25)] and slept[-1] == 2.0


def test_the_cross_asks_for_task_8_s_waits() -> None:
    args = cross.parse_args(["agents", "postgres", "64/min", "--retry-to-deadline", "--task8-retries"])
    assert cross.agent_env(args, cross.Postgres())["TPCC_TASK8_RETRIES"] == "1"
    args = cross.parse_args(["agents", "postgres", "64/min", "--retry-to-deadline"])
    assert "TPCC_TASK8_RETRIES" not in cross.agent_env(args, cross.Postgres())


def test_dory_s_limits_with_retry_to_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[dict[str, Any]] = []

    class Runner:
        def __init__(self, engine: Any, **settings: Any) -> None:
            made.append(settings)

        def close(self) -> None:
            pass

    monkeypatch.setattr(ta, "DoryRunner", Runner)
    monkeypatch.setattr(ta, "TPCC_DATABASE_URL", "postgresql+psycopg://nobody@127.0.0.1:1/none")
    monkeypatch.setenv("MOCK_LLM", "1")
    model = ta.CountedModel(ta.model_name(), observing=True)
    ta.make_method("dory-c2", model, True, 100.0)
    monkeypatch.setattr(ta, "RETRY_TO_DEADLINE", True)
    monkeypatch.setattr(ta, "POOL_SIZE", 256)
    ta.make_method("dory-c2", model, True, 100.0)
    before, after = made
    assert (before["K"], after["K"]) == (24, 1_000_000)
    assert before["engine_kwargs"]["pool_size"] == 128 and after["engine_kwargs"]["pool_size"] == 256
    assert before["deadline_seconds"] == after["deadline_seconds"] == 100.0
    # On SQL Server the lock wait is task 8's.
    engine = ta.create_engine("sqlite://")
    monkeypatch.setattr(ta, "create_engine", lambda *args, **kwargs: engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("ATTACH ':memory:' AS sys")
        conn.exec_driver_sql("CREATE TABLE sys.tables (is_memory_optimized INTEGER)")
    monkeypatch.setattr(ta, "MSSQL", True)
    ta.make_method("dory-c2", model, True, 100.0)
    assert made[-1]["outside_v_lock_timeout_ms"] == 200
    assert "outside_v_lock_timeout_ms" not in after


def test_a_baseline_without_a_deadline_keeps_its_retries() -> None:
    method = Slow(0.0)
    record = asyncio.run(method.execute(ta.Request(warehouse_id=1, district_id=1, customer_id=1), "x"))
    assert record["status"] == "SUCCESS" and "timed_out" not in record


def test_deadline_is_for_the_open_loop() -> None:
    with pytest.raises(SystemExit):
        ta.parse_args(["--method", "nocc", "--deadline", "100"])
    assert ta.parse_args(["--method", "nocc", "--arrival-rate", "1", "--deadline", "100"]).deadline == 100.0


def test_behind_is_under_90_percent_placed_or_arrivals_missed() -> None:
    assert not cross.behind({"success_share": 0.95, "missed": 0, "planned": 300})
    assert cross.behind({"success_share": 0.85, "missed": 0, "planned": 300})
    assert cross.behind({"success_share": 1.0, "missed": 4, "planned": 300})
    assert cross.behind({"success_share": None, "missed": 0, "planned": 0})


def test_a_timed_out_request_counts_as_its_deadline() -> None:
    summary = {"deadline_seconds": 100.0, "open_loop": {
        "arrival_rate_target": 0.1, "measurement_duration_s": 60, "planned_arrivals": 2, "submitted_arrivals": 2,
        "missed_arrivals": 0}}
    records = [record(0, 15.0, tool_calls={"a": 3}, attempt_history=[]),
               {**record(1, 260.0, "FAILED", 30, timed_out=True), "end_to_end_latency_s": 250.0,
                "dory": {"conflicts": 2, "deviations": 3}}]
    line = cross.agent_line(summary, records)
    assert line["latency_s"]["avg"] == 132.5 and line["latency_capped_s"]["avg"] == 57.5
    assert line["success_latency_s"] == {"avg": 15.0, "p95": 15.0}
    assert line["tool_calls_per_success"] == 3.0 and line["aborts_per_success"] == 0.0


def test_aborts_are_failed_attempts_or_failed_validates() -> None:
    assert cross.aborts({"attempt_history": [{}, {}]}) == 2
    assert cross.aborts({"dory": {"conflicts": 1, "deviations": 4, "validates": 9}}) == 5


def test_backlog_growth_is_the_slope_over_the_rate() -> None:
    assert cross.growth([(0, 0), (1, 10), (2, 20), (3, 30)], 100.0) == 0.1
    assert cross.growth([(0, 5), (1, 5), (2, 5)], 100.0) == 0.0
    assert cross.growth([(0, 5)], 100.0) is None


def test_the_timeline_puts_both_loads_in_5_second_steps() -> None:
    begin = 1000.0
    current = [(begin + 1, "RESPONSE", {"count": 100}), (begin + 1, "OPEN_LOOP", {"arrived": 101, "queue": 1}),
               (begin + 6, "RESPONSE", {"count": 90}), (begin + 6, "RESPONSE_ERR", {"count": 10}),
               (begin + 6, "OPEN_LOOP", {"arrived": 100, "queue": 0})]
    records = [{"scheduled_s": 0.0, "finished_s": 7.0, "status": "SUCCESS"},
               {"scheduled_s": 4.0, "finished_s": 12.0, "status": "FAILED"}]
    rows = cross.timeline(begin, 10, current, records)
    assert [r["t_s"] for r in rows] == [5, 10, 15]
    assert (rows[0]["oltp_done"], rows[0]["oltp_arrived"], rows[0]["oltp_queue"]) == (100, 101, 1)
    assert (rows[1]["oltp_done"], rows[1]["oltp_queue"]) == (100, 0)
    assert (rows[0]["agent_arrived"], rows[0]["agent_in_progress"]) == (2, 2)
    assert (rows[1]["agent_ended"], rows[1]["agent_placed"], rows[1]["agent_in_progress"]) == (1, 1, 1)
    assert (rows[2]["agent_ended"], rows[2]["agent_placed"]) == (1, 0)


def test_stamped_lines_keep_their_time() -> None:
    text = "1000.500 " + GOTPC.splitlines()[0] + "\n1001.000 Finished\n"
    [(at, op, fields)] = cross.stamped(text)
    assert at == 1000.5 and op == "NEW_ORDER" and fields["count"] == 45


def test_a_child_stamps_its_lines_and_sees_its_marker(tmp_path: Path) -> None:
    child = cross.Child([sys.executable, "-c", "print('a'); print('[MEASUREMENT START] x'); print('b')"],
                        dict(__import__("os").environ), tmp_path / "c.log", marker="[MEASUREMENT START]")
    assert child.seen.wait(10)
    status, cpu = child.wait()
    lines = (tmp_path / "c.log").read_text().splitlines()
    assert status == 0 and cpu >= 0 and len(lines) == 3
    assert lines[1].split(" ", 1)[1] == "[MEASUREMENT START] x" and abs(float(lines[1].split()[0]) - child.marker_epoch) < 0.001


def test_point_takes_both_rates_and_the_methods() -> None:
    args = cross.parse_args(["point", "0.25", "900"])
    assert (args.agent_rate, args.oltp_rate, args.methods, args.seconds) == (0.25, 900.0, list(cross.METHODS), 300)
    assert cross.parse_args(["point", "0.5", "900", "dory", "nocc"]).methods == ["dory", "nocc"]
    with pytest.raises(SystemExit):
        cross.parse_args(["point", "0.5", "900", "dory-dbos"])
    assert cross.parse_args(["point", "0.5", "900", "long-occ"]).methods == ["long-occ"]


@pytest.mark.parametrize("count", [3, 1])
def test_another_warehouse_count_gets_databases_of_its_own(monkeypatch: pytest.MonkeyPatch, count: int) -> None:
    import importlib

    assert (cross.WAREHOUSES, cross.TEMPLATE, cross.DATABASE, len(ta.WAREHOUSE_IDS)) == (
        20, "tpcc_cross_tpl", "tpcc_cross", 20)
    monkeypatch.delenv("CROSS_TEMPLATE", raising=False)
    monkeypatch.delenv("CROSS_DATABASE", raising=False)
    monkeypatch.setenv("CROSS_WAREHOUSES", str(count))
    monkeypatch.setenv("TPCC_WAREHOUSES", str(count))
    try:
        other, agent = importlib.reload(cross), importlib.reload(ta)
        assert (other.WAREHOUSES, other.TEMPLATE, other.DATABASE) == (
            count, f"tpcc_cross_tpl_w{count}", f"tpcc_cross_w{count}")
        assert f"{other.TEMPLATE}_2pl" == f"tpcc_cross_tpl_w{count}_2pl"
        assert agent.WAREHOUSE_IDS == tuple(range(1, count + 1))
        env = other.agent_env(other.parse_args(["point", "4/min", "300", "long-2pl"]),
                              type("Db", (), {"agent_url": lambda self: "x"})())
        # His mock refuses fewer than 3 warehouses; below 3 the tool answers for the ones that exist.
        assert (env["MOCK_WAREHOUSES"], env["TPCC_WAREHOUSES"]) == ("3", str(count))
    finally:
        monkeypatch.delenv("CROSS_WAREHOUSES")
        monkeypatch.delenv("TPCC_WAREHOUSES")
        importlib.reload(cross)
        importlib.reload(ta)


def test_transactions_are_timed_from_begin_to_commit_or_rollback(tmp_path: Path) -> None:
    from sqlalchemy import create_engine, text

    ta.watch_transactions()
    t0 = time.perf_counter()
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("select 1"))
    with engine.connect() as conn:
        conn.begin()
        conn.rollback()
    got = ta.transactions_in(t0, 60.0, str(tmp_path / "t.csv"))
    assert got["count"] >= 2 and got["commits"] >= 1
    assert (tmp_path / "t.csv").read_text().startswith("began_s,ms,how")


def test_a_restored_2pl_database_is_read_into_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    statements: list[str] = []

    class Result:
        def all(self):
            return [("stock", "PK__stock"), ("customer", "idx_customer")]

        def scalar(self):
            return 0

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def exec_driver_sql(self, statement, *args):
            statements.append(statement)
            return Result()

    class Engine:
        def connect(self):
            return Conn()

        def dispose(self):
            pass

    db = cross.SqlServer(memory=False)
    monkeypatch.setattr(db, "engine", lambda database="master": Engine())
    db.warm()
    assert statements[1:] == ["SELECT COUNT_BIG(*) FROM [stock] WITH (INDEX([PK__stock]))",
                              "SELECT COUNT_BIG(*) FROM [customer] WITH (INDEX([idx_customer]))"]


def test_a_restored_database_runs_serial_plans_on_fresh_statistics(monkeypatch: pytest.MonkeyPatch) -> None:
    statements: list[str] = []

    class Result:
        def all(self):
            return [("orders_m",), ("stock_m",)]

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def exec_driver_sql(self, statement, *args):
            statements.append(statement)
            return Result()

    class Engine:
        def connect(self):
            return Conn()

        def dispose(self):
            pass

    db = cross.SqlServer(memory=True)
    monkeypatch.setattr(db, "engine", lambda database="master": Engine())
    db.tune()
    assert statements[0] == f"ALTER DATABASE [{db.database}] SET AUTO_UPDATE_STATISTICS_ASYNC ON"
    assert statements[1] == "ALTER DATABASE SCOPED CONFIGURATION SET MAXDOP = 1"
    assert statements[3:] == ["UPDATE STATISTICS [orders_m]", "UPDATE STATISTICS [stock_m]"]


def _reset_recorder(monkeypatch: pytest.MonkeyPatch, failures: list[Exception]) -> tuple[Any, list[str]]:
    """A memory-optimized SqlServer whose engine records the statements; each RESTORE raises the next failure."""

    statements: list[str] = []

    class Result:
        def mappings(self):
            return self

        def all(self):
            return [{"Type": "D", "LogicalName": "data"}, {"Type": "L", "LogicalName": "log"}]

        def one(self):
            return ("/data/", "/log/")

        def scalar(self):
            return "ONLINE"

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def exec_driver_sql(self, statement, *args):
            statements.append(statement)
            return Result()

    class Engine:
        def connect(self):
            return Conn()

        def dispose(self):
            pass

    def run_to_end(conn, statement):
        statements.append(statement)
        if failures:
            raise failures.pop(0)

    db = cross.SqlServer(memory=True)
    monkeypatch.setattr(db, "engine", lambda database="master": Engine())
    monkeypatch.setattr(db, "run_to_end", run_to_end)
    monkeypatch.setattr(db, "tune", lambda: None)
    monkeypatch.setattr(cross.time, "sleep", lambda s: None)
    return db, statements


def test_a_restore_that_fails_in_the_engine_is_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    error = Exception("Restore operation failed for database 'x' with internal error code '0x82000007'. (41316)")
    db, statements = _reset_recorder(monkeypatch, [error])
    db.reset()
    assert sum(s.startswith("RESTORE DATABASE") for s in statements) == 2
    assert statements[-1].endswith("SET MULTI_USER")


def test_a_restore_is_tried_at_most_restore_tries_times(monkeypatch: pytest.MonkeyPatch) -> None:
    errors = [Exception(f"(41316) try {n}") for n in range(cross.RESTORE_TRIES)]
    db, statements = _reset_recorder(monkeypatch, errors)
    with pytest.raises(Exception, match="try"):
        db.reset()
    assert sum(s.startswith("RESTORE DATABASE") for s in statements) == cross.RESTORE_TRIES


def test_another_restore_error_is_not_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    db, statements = _reset_recorder(monkeypatch, [Exception("Cannot open backup device (3201)")])
    with pytest.raises(Exception, match="3201"):
        db.reset()
    assert sum(s.startswith("RESTORE DATABASE") for s in statements) == 1


def test_skip_done_leaves_out_the_runs_in_the_lines(tmp_path: Path) -> None:
    (tmp_path / "agents.jsonl").write_text(json.dumps({"run": "agents-nocc-a0.1"}) + "\n")
    on = cross.argparse.Namespace(skip_done=True)
    off = cross.argparse.Namespace(skip_done=False)
    assert cross.already_run(tmp_path, "agents.jsonl", "agents-nocc-a0.1", on)
    assert not cross.already_run(tmp_path, "agents.jsonl", "agents-nocc-a0.2", on)
    assert not cross.already_run(tmp_path, "agents.jsonl", "agents-nocc-a0.1", off)
    assert not cross.already_run(tmp_path, "cross.jsonl", "agents-nocc-a0.1", on)


def test_agents_skips_the_rates_it_has(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Through agents() itself: a rate in agents.jsonl runs no reset and no agent; the others run."""

    (tmp_path / "agents.jsonl").write_text(json.dumps({"run": "agents-nocc-a0.1"}) + "\n")
    resets: list[str] = []

    class Db:
        kind = "pg"
        container = None

        def reset(self) -> float:
            resets.append("reset")
            raise RuntimeError("stop here")

    monkeypatch.setattr(cross, "database_of", lambda method: Db())
    monkeypatch.setattr(cross, "agent_env", lambda args, db: {})
    args = cross.argparse.Namespace(method="nocc", rates=[0.1], out=str(tmp_path), skip_done=True)
    cross.agents(args)  # 6/min is 0.1 a second: in the lines, so nothing runs
    assert resets == []
    args.rates = [0.2]
    with pytest.raises(RuntimeError, match="stop here"):
        cross.agents(args)
    assert resets == ["reset"]



def test_early_validation_reaches_the_agent_and_the_run_s_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Db:
        kind = "pg"
        container = None

        def agent_url(self) -> str:
            return "postgresql+psycopg:///x"

        def reset(self) -> float:
            raise RuntimeError("reset")

    monkeypatch.setenv("TPCC_EARLY_VALIDATION", "observe")  # the caller's own is never passed on
    given = ["agents", "dory-c2", "0.1", "--skip-done", "--out", str(tmp_path)]
    assert "TPCC_EARLY_VALIDATION" not in cross.agent_env(cross.parse_args(given), Db())
    args = cross.parse_args([*given, "--early-validation", "off"])
    assert cross.agent_env(args, Db())["TPCC_EARLY_VALIDATION"] == "off"

    monkeypatch.setattr(cross, "database_of", lambda method: Db())
    (tmp_path / "agents.jsonl").write_text(json.dumps({"run": "agents-dory-c2-a0.1-early-off"}) + "\n")
    cross.agents(args)  # in the lines: nothing runs
    with pytest.raises(RuntimeError, match="reset"):  # with the setting's other value it is another run
        cross.agents(cross.parse_args([*given, "--early-validation", "repair"]))


CLIENT = """
import asyncio, sys, time
sys.path.insert(0, {directory!r})
import tpcc_agents as ta

class Quick(ta.Method):
    name = "nocc"

    async def execute(self, req, label):
        await asyncio.sleep(0.01)
        return {{"status": "SUCCESS", "customer_id": req.customer_id, "attempts": 1, "attempt_history": []}}

ta.make_method = lambda *a: (Quick(), lambda: None)
ta.main(sys.argv[1:])
"""


def test_several_clients_send_the_one_plan_s_requests(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOCK_LLM", "1")
    monkeypatch.delenv("TPCC_SAMPLED_LATENCY", raising=False)
    monkeypatch.setattr(ta, "SAMPLED_LATENCY", None)
    script = tmp_path / "client.py"
    script.write_text(CLIENT.format(directory=str(Path(ta.__file__).parent)))
    real = ta.client_command
    monkeypatch.setattr(ta, "client_command", lambda args, part, stem: [
        str(script) if x.endswith("tpcc_agents.py") else x for x in real(args, part, stem)])
    out, records, transactions = (tmp_path / x for x in ("s.json", "r.jsonl", "t.csv"))
    summary = ta.main(["--method", "nocc", "--arrival-rate", "10", "--duration", "2", "--max-inflight", "10",
                       "--clients", "3", "--skewness", "1.5", "--deadline", "100", "--out", str(out),
                       "--records", str(records), "--transactions", str(transactions)])
    rows = [json.loads(line) for line in records.read_text().splitlines()]
    plan = ta.Customers(1.5, sort=True).arrival_plan(20, 42)
    assert [r["arrival_id"] for r in rows] == list(range(20))  # each once, in the plan's order
    assert [r["customer_id"] for r in rows] == [req.customer_id for req in plan]
    assert [r["scheduled_s"] for r in rows] == pytest.approx([i / 10 for i in range(20)], abs=1e-3)
    assert all(0 <= r["dispatch_lag_s"] < 0.5 for r in rows)
    stats = summary["open_loop"]
    assert (stats["planned_arrivals"], stats["submitted_arrivals"], stats["missed_arrivals"]) == (20, 20, 0)
    assert stats["arrival_rate_target"] == 10 and stats["clients"]["processes"] == 3
    assert len(stats["clients"]["cores"]) == 3
    assert stats["transactions_in_window"]["count"] == 0
    assert json.loads(out.read_text())["success_count"] == 20
    line = cross.agent_line(summary, rows, 100)
    assert (line["planned"], line["submitted"], line["succeeded"]) == (20, 20, 20)


def test_a_client_that_fails_ends_the_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOCK_LLM", "1")
    monkeypatch.setattr(ta, "SAMPLED_LATENCY", None)
    monkeypatch.setattr(ta, "client_command", lambda args, part, stem: [sys.executable, "-c", "raise SystemExit(3)"])
    with pytest.raises(SystemExit, match="did not get ready"):
        ta.main(["--method", "nocc", "--arrival-rate", "1", "--duration", "1", "--clients", "2"])


def test_clients_are_for_the_open_loop_and_the_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOCK_LLM", "1")
    with pytest.raises(SystemExit):
        ta.parse_args(["--method", "nocc", "--clients", "2"])
    monkeypatch.setenv("MOCK_LLM", "0")
    with pytest.raises(SystemExit):
        ta.parse_args(["--method", "nocc", "--arrival-rate", "1", "--clients", "2"])


def test_the_pool_holds_a_client_s_share(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TPCC_POOL_SIZE", raising=False)
    db = type("Db", (), {"agent_url": lambda self: "x"})()
    four = cross.parse_args(["agents", "postgres", "4/min", "--max-inflight", "512", "--clients", "4"])
    assert "TPCC_POOL_SIZE" not in cross.agent_env(four, db)  # 128 each, the default
    command = cross.agent_command(four, "postgres", four.rates[0], Path("out"), "x")
    assert command[command.index("--clients") + 1] == "4"
    one = cross.parse_args(["agents", "postgres", "4/min", "--max-inflight", "512"])
    assert cross.agent_env(one, db)["TPCC_POOL_SIZE"] == "512"
    assert "--clients" not in cross.agent_command(one, "postgres", one.rates[0], Path("out"), "x")
