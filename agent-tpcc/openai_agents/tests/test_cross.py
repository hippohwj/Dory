"""
cross.py's reading of go-tpc-open and of the agent's runs, and the agent's
--deadline, without a database.

From agent-tpcc/:
    PYTHONPATH=../dory-openai-agents:../dory-core:../toolspec python -m pytest -q openai_agents/tests
"""

from __future__ import annotations

import asyncio
import json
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
    assert "| 100 | 32 | 94.5 | 94.50% | 10 | 7.0 / 33.5 | 10 | 1.1 | None | 50% |" in text
    assert "agent" not in text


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
