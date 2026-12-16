"""
One line per run of a run_interference.sh result directory, for keeping the
results without the logs:

  summary.csv   the agent's summary (requests, latency, model calls, Dory's
                counts) and go-tpc's NewOrder line, one row per run
  gotpc.jsonl   go-tpc's final [Summary] lines, one per run and transaction type

From agent-tpcc/:  python openai_agents/summarize_interference.py openai_agents/results/<directory>
It reads <run>.summary.json and <run>.gotpc.log, so run it where the logs are.
dory-dbos's summaries (dbos_dory_mock.py, his program's summary) have no
records and no Dory counts; their model calls are a total.
"""

from __future__ import annotations

import csv
import glob
import json
import os
import re
import sys
from typing import Any

SUMMARY = re.compile(
    r"\[Summary\] (?P<type>[A-Z_]+) - Takes\(s\): (?P<takes_s>[\d.]+), Count: (?P<count>\d+), TPM: (?P<tpm>[\d.]+)"
    r"(?:, Sum\(ms\): [\d.]+, Avg\(ms\): (?P<avg_ms>[\d.]+), 50th\(ms\): (?P<p50_ms>[\d.]+), 90th\(ms\): (?P<p90_ms>[\d.]+),"
    r" 95th\(ms\): (?P<p95_ms>[\d.]+), 99th\(ms\): (?P<p99_ms>[\d.]+), 99\.9th\(ms\): (?P<p999_ms>[\d.]+),"
    r" Max\(ms\): (?P<max_ms>[\d.]+))?"
)
RUN = re.compile(r"^(?P<method>.+)-s(?P<skewness>[\d.]+)-r(?P<repeat>\d+)$")
ORDER = {"postgres": 0, "nocc": 1, "dory-dbos": 2, "dory": 3, "dory-c2": 4}


def gotpc_lines(path: str) -> list[dict[str, Any]]:
    if not os.path.exists(path):
        return []
    rows = []
    for m in SUMMARY.finditer(open(path).read()):
        row: dict[str, Any] = {"type": m["type"]}
        for key, value in m.groupdict().items():
            if key != "type" and value is not None:
                row[key] = int(value) if key == "count" else float(value)
        rows.append(row)
    return rows


def main(directory: str) -> None:
    rows, gotpc = [], []
    for path in glob.glob(os.path.join(directory, "*.summary.json")):
        run = os.path.basename(path)[: -len(".summary.json")]
        name = RUN.match(run)
        s = json.load(open(path))
        lat = s.get("latency_seconds") or {}
        calls = s.get("model_calls_per_request")
        if calls is None and s.get("model_calls") is not None and s.get("completed_count"):
            calls = s["model_calls"] / s["completed_count"]  # dory-dbos (dbos_dory_mock.py): a total
        dory = s.get("dory") or {}
        lines = gotpc_lines(os.path.join(directory, run + ".gotpc.log"))
        gotpc += [{"run": run, **line} for line in lines]
        new_order = next((line for line in lines if line["type"] == "NEW_ORDER"), {})
        rows.append({
            "run": run,
            "method": name["method"] if name else s.get("method"),
            "skewness": float(name["skewness"]) if name else s.get("skewness"),
            "repeat": int(name["repeat"]) if name else 1,
            "requests": s.get("logical_workflow_count"),
            "succeeded": s.get("success_count"),
            "failed": s.get("failure_count"),
            "no_order": s.get("no_order_count"),
            "wall_seconds": round(s.get("wall_seconds", 0), 1),
            "latency_mean_s": round(lat.get("mean", 0), 2),
            "latency_p50_s": round(lat.get("p50", 0), 2),
            "latency_p95_s": round(lat.get("p95", 0), 2),
            "latency_p99_s": round(lat.get("p99", 0), 2),
            "latency_max_s": round(lat.get("max", 0), 2),
            "succeeded_per_minute": round(60 * s.get("throughput", 0), 2),
            "model_calls_per_request": round(calls or 0, 3),
            "loop_runs_per_request": s.get("loop_runs_per_request"),
            "dory_validates": dory.get("validates"),
            "dory_conflicts": dory.get("conflicts"),
            "dory_deviations": dory.get("deviations"),
            "dory_repairs": dory.get("repairs"),
            "dory_model_reused": dory.get("model_reused"),
            "replies_with_the_order_id": s.get("replies_with_the_order_id"),
            "gotpc_new_order_tpm": new_order.get("tpm"),
            "gotpc_new_order_count": new_order.get("count"),
            "gotpc_new_order_avg_ms": new_order.get("avg_ms"),
            "gotpc_new_order_p95_ms": new_order.get("p95_ms"),
        })
    rows.sort(key=lambda r: (r["skewness"], ORDER.get(r["method"], 9), r["method"], r["repeat"]))
    with open(os.path.join(directory, "summary.csv"), "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with open(os.path.join(directory, "gotpc.jsonl"), "w") as fh:
        for line in sorted(gotpc, key=lambda r: (r["run"], r["type"])):
            fh.write(json.dumps(line) + "\n")
    print(f"{directory}: {len(rows)} runs, {len(gotpc)} go-tpc lines")


if __name__ == "__main__":
    for directory in sys.argv[1:]:
        main(directory)
