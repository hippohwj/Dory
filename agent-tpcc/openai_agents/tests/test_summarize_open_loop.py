"""summarize_open_loop.py's window arithmetic, on stamped go-tpc lines (no database)."""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import summarize_open_loop as s  # noqa: E402


def line(stamp: float, kind: str, count: int, avg: float = 10.0) -> str:
    return (f"{stamp:.3f} [Current] {kind} - Takes(s): 1.0, Count: {count}, TPM: {count * 60:.1f}, "
            f"Sum(ms): {count * avg:.1f}, Avg(ms): {avg:.1f}, 50th(ms): 9.4, 90th(ms): 12.6, 95th(ms): 14.7, "
            f"99th(ms): 21.0, 99.9th(ms): 28.3, Max(ms): 28.3\n")


def test_an_interval_counts_by_its_share_inside_the_window(tmp_path):
    log = tmp_path / "x.gotpc.log"
    # intervals (99, 100], (100, 101], (101, 102], (102, 103]: 10 NewOrders each
    log.write_text("".join(line(100.0 + i, "NEW_ORDER", 10) for i in range(4)) + "100.5 [WARN] something\n")
    w = s.in_window(s.intervals(str(log)), 99.5, 102.5)  # half of the first, two whole, half of the last
    assert w["NEW_ORDER"]["count"] == 30.0
    assert w["NEW_ORDER"]["tpm"] == 600.0
    assert w["NEW_ORDER"]["avg_ms"] == 10.0


def test_summarize_compares_a_run_with_the_baseline(tmp_path):
    d = tmp_path
    (d / "oltp-only.gotpc.log").write_text("".join(line(10.0 + i, "NEW_ORDER", 20) for i in range(1, 11)))
    (d / "oltp-only.window.json").write_text(json.dumps(
        {"measurement_start_epoch": 10.0, "measurement_end_epoch": 20.0, "go_tpc_threads": 4}))
    (d / "dory-a2.gotpc.log").write_text("".join(line(50.0 + i, "NEW_ORDER", 10, 30.0) for i in range(1, 21)))
    (d / "dory-a2.summary.json").write_text(json.dumps({
        "method": "dory", "success_count": 19, "failure_count": 1, "no_order_count": 0, "completed_count": 20,
        "latency_seconds": {"mean": 16.0}, "model_calls_per_request": 5.2, "dory": {"validates": 30},
        "open_loop": {"measurement_start_epoch": 50.0, "measurement_end_epoch": 60.0, "measurement_duration_s": 10,
                      "arrival_rate_target": 2.0, "submitted_arrivals": 20,
                      "end_to_end_latency_seconds": {"mean": 16.5, "p95": 20.0}, "drain_seconds": 10.0},
    }))
    s.summarize(str(d))
    rows = {r["run"]: r for r in __import__("csv").DictReader(open(d / "summary.csv"))}
    assert float(rows["oltp-only"]["gotpc_new_order_tpm"]) == 1200.0
    assert float(rows["dory-a2"]["gotpc_new_order_tpm"]) == 600.0
    assert float(rows["dory-a2"]["gotpc_new_order_pct_of_baseline"]) == 50.0
    assert float(rows["dory-a2"]["gotpc_drain_new_order_tpm"]) == 600.0
    assert float(rows["dory-a2"]["success_pct"]) == 95.0
    assert rows["dory-a2"]["method"] == "dory" and float(rows["dory-a2"]["arrival_rate"]) == 2.0
