"""
The two halves of run_open_loop.sh's bookkeeping.

  stamp                  copies standard input to standard output, each line
                         after the time it arrived (seconds since the epoch);
                         run_open_loop.sh passes go-tpc's output through it
  summarize DIRECTORY    one row per run in DIRECTORY/summary.csv and go-tpc's
                         transactions inside each window in gotpc.jsonl

go-tpc prints a [Current] line per transaction type every interval: the count
of the interval that ends when the line is printed. A run's OLTP numbers are
those inside the agent's measurement window (the summary's open_loop
measurement_start_epoch to measurement_end_epoch, the arrivals; not the
drain), an interval that straddles an end of the window counted by the share
inside it; the baseline is go-tpc alone over a window of the same length
(oltp-only.window.json). The drain's NewOrders are a column of their own.

From agent-tpcc/:  python openai_agents/summarize_open_loop.py summarize openai_agents/results/<directory>
It reads the stamped <run>.gotpc.log, so run it where the logs are.
"""

from __future__ import annotations

import csv
import glob
import json
import os
import re
import sys
import time
from typing import Any, Optional

CURRENT = re.compile(
    r"^(?P<stamp>\d+\.\d+) \[Current\] (?P<type>[A-Z_]+) - Takes\(s\): (?P<takes>[\d.]+), Count: (?P<count>\d+)"
    r"(?:, TPM: [\d.]+, Sum\(ms\): [\d.]+, Avg\(ms\): (?P<avg_ms>[\d.]+))?"
)
RUN = re.compile(r"^(?P<method>.+)-a(?P<rate>[\d.]+)$")
ORDER = {"postgres": 0, "nocc": 1, "dory": 2, "dory-c2": 3}


def stamp() -> None:
    for line in sys.stdin:
        sys.stdout.write(f"{time.time():.3f} {line}")
        sys.stdout.flush()


def intervals(path: str) -> list[dict[str, Any]]:
    """go-tpc's [Current] lines: type, the interval [begin, end] and its count."""

    rows = []
    if not os.path.exists(path):
        return rows
    for line in open(path):
        m = CURRENT.match(line)
        if m:
            end, takes = float(m["stamp"]), float(m["takes"])
            rows.append({
                "type": m["type"], "begin": end - takes, "end": end, "count": int(m["count"]),
                "avg_ms": float(m["avg_ms"]) if m["avg_ms"] is not None else None,
            })
    return rows


def in_window(rows: list[dict[str, Any]], begin: float, end: float) -> dict[str, dict[str, Any]]:
    """Per transaction type: the count inside [begin, end] (an interval by its
    share inside) and the average latency, weighted by count."""

    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        length = r["end"] - r["begin"]
        inside = max(0.0, min(r["end"], end) - max(r["begin"], begin))
        if length <= 0 or inside <= 0:
            continue
        share = inside / length
        t = out.setdefault(r["type"], {"count": 0.0, "weighted_ms": 0.0, "weighted": 0.0})
        t["count"] += r["count"] * share
        if r["avg_ms"] is not None:
            t["weighted_ms"] += r["avg_ms"] * r["count"] * share
            t["weighted"] += r["count"] * share
    seconds = end - begin
    return {
        kind: {
            "count": round(t["count"], 1),
            "tpm": round(t["count"] * 60 / seconds, 1) if seconds > 0 else None,
            "avg_ms": round(t["weighted_ms"] / t["weighted"], 2) if t["weighted"] > 0 else None,
        }
        for kind, t in out.items()
    }


def last_end(rows: list[dict[str, Any]]) -> Optional[float]:
    return max((r["end"] for r in rows), default=None)


def summarize(directory: str) -> None:
    rows, gotpc = [], []
    baseline_tpm = None
    window_path = os.path.join(directory, "oltp-only.window.json")
    if os.path.exists(window_path):
        w = json.load(open(window_path))
        base = in_window(intervals(os.path.join(directory, "oltp-only.gotpc.log")),
                         w["measurement_start_epoch"], w["measurement_end_epoch"])
        baseline_tpm = (base.get("NEW_ORDER") or {}).get("tpm")
        gotpc += [{"run": "oltp-only", "part": "window", "type": k, **v} for k, v in base.items()]
        rows.append({"run": "oltp-only", "method": "oltp-only", "gotpc_new_order_tpm": baseline_tpm,
                     "gotpc_new_order_avg_ms": (base.get("NEW_ORDER") or {}).get("avg_ms"),
                     "gotpc_new_order_pct_of_baseline": 100.0 if baseline_tpm else None})

    for path in glob.glob(os.path.join(directory, "*.summary.json")):
        run = os.path.basename(path)[: -len(".summary.json")]
        name = RUN.match(run)
        s = json.load(open(path))
        o = s.get("open_loop") or {}
        lines = intervals(os.path.join(directory, run + ".gotpc.log"))
        begin, end = o.get("measurement_start_epoch"), o.get("measurement_end_epoch")
        window = in_window(lines, begin, end) if begin is not None else {}
        stop = last_end(lines)
        drain = in_window(lines, end, stop) if end is not None and stop is not None and stop > end else {}
        gotpc += [{"run": run, "part": "window", "type": k, **v} for k, v in window.items()]
        gotpc += [{"run": run, "part": "drain", "type": k, **v} for k, v in drain.items()]
        new_order = window.get("NEW_ORDER") or {}
        e2e = o.get("end_to_end_latency_seconds") or {}
        lat = s.get("latency_seconds") or {}
        dory = s.get("dory") or {}
        rows.append({
            "run": run,
            "method": name["method"] if name else s.get("method"),
            "arrival_rate": float(name["rate"]) if name else o.get("arrival_rate_target"),
            "window_seconds": o.get("measurement_duration_s"),
            "submitted": o.get("submitted_arrivals"),
            "missed_arrivals": o.get("missed_arrivals"),
            "succeeded": s.get("success_count"),
            "failed": s.get("failure_count"),
            "no_order": s.get("no_order_count"),
            "success_pct": round(100 * s["success_count"] / s["completed_count"], 1) if s.get("completed_count") else None,
            "completed_in_window": o.get("completed_in_window"),
            "successful_in_window": o.get("successful_in_window"),
            "goodput_in_window_per_s": o.get("goodput_in_window"),
            "running_at_cutoff": o.get("running_at_cutoff"),
            "queued_at_cutoff": o.get("queued_at_cutoff"),
            "peak_active_in_window": o.get("peak_active_in_window"),
            "drain_seconds": round(o.get("drain_seconds", 0), 1),
            "latency_mean_s": round(e2e.get("mean", 0), 2),
            "latency_p95_s": round(e2e.get("p95", 0), 2),
            "service_latency_mean_s": round(lat.get("mean", 0), 2),
            "queue_wait_mean_s": round((o.get("queue_wait_seconds") or {}).get("mean", 0), 2),
            "model_calls_per_request": round(s.get("model_calls_per_request") or 0, 3),
            "dory_validates": dory.get("validates"),
            "dory_conflicts": dory.get("conflicts"),
            "dory_deviations": dory.get("deviations"),
            "dory_repairs": dory.get("repairs"),
            "dory_early_repairs": dory.get("early_repairs"),
            "dory_early_ends": dory.get("early_ends"),
            "early_validation": s.get("early_validation"),
            "gotpc_new_order_tpm": new_order.get("tpm"),
            "gotpc_new_order_avg_ms": new_order.get("avg_ms"),
            "gotpc_new_order_pct_of_baseline": (
                round(100 * new_order["tpm"] / baseline_tpm, 1) if baseline_tpm and new_order.get("tpm") is not None else None
            ),
            "gotpc_drain_new_order_tpm": (drain.get("NEW_ORDER") or {}).get("tpm"),
        })
    if not rows:
        print(f"{directory}: nothing to summarize")
        return
    rows.sort(key=lambda r: (r.get("arrival_rate") or 0, ORDER.get(r["method"], -1), r["run"]))
    fields: list[str] = []
    for r in rows:
        fields += [k for k in r if k not in fields]
    with open(os.path.join(directory, "summary.csv"), "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    with open(os.path.join(directory, "gotpc.jsonl"), "w") as fh:
        for line in sorted(gotpc, key=lambda r: (r["run"], r["part"], r["type"])):
            fh.write(json.dumps(line) + "\n")
    print(f"{directory}: {len(rows)} rows (baseline NEW_ORDER tpm {baseline_tpm})")


if __name__ == "__main__":
    if sys.argv[1:2] == ["stamp"]:
        stamp()
    elif sys.argv[1:2] == ["summarize"] and len(sys.argv) > 2:
        for d in sys.argv[2:]:
            summarize(d)
    else:
        sys.exit(__doc__)
