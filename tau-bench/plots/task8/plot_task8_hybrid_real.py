#!/usr/bin/env python3
"""
The hybrid task 8 on a real model, by skewness: task 8's agents with b_oltp's
OLTP transactions beside them (16 workers and 16 b_oltp threads, think 15 s,
gpt-4o, d = 0, a 100 s request deadline, h = 0-1), one line or bar group per
transaction protocol, from the committed
results/task8-hybrid-real-gpt-4o-dl100-skew-<database>-<protocol>:

    Plain     pg-plain        PostgreSQL, no transaction around the task
    Long-SSI  pg-long-ssi     PostgreSQL, one SERIALIZABLE transaction
    Long-2PL  mssql-long-2pl  SQL Server, lock-based, the seat rows read under update locks
    Long-OCC  mssql-long-occ  SQL Server, memory-optimized tables

The style and the figure helpers are plot_task8_paper.py's, imported
unchanged; Plain and Long-SSI keep its colors and markers, and the two
protocols it has no entry for get theirs in this process only:

    task8-hybrid-real-skew-booked            tasks booked, of the 48 of a point (lines)
    task8-hybrid-real-skew-llm-calls         LLM calls per task, every execution (grouped bars)
    task8-hybrid-real-skew-latency           average latency per task (lines)
    task8-hybrid-real-skew-latency-p95       its 95th percentile (lines)
    task8-hybrid-real-skew-oltp-throughput   b_oltp transactions done per minute (lines)
    task8-hybrid-real-skew-oltp-latency      b_oltp's average latency, lock waits and retries
                                             included (lines, log y)
    task8-hybrid-real-skew-oltp-latency-p95  its 95th percentile (lines, log y)
    task8-hybrid-real-skew.csv               the numbers behind them, per protocol and h

A task's latency is over every task of the point: one that timed out counts
with its deadline, 100 s (the summary's latency columns leave such tasks
out, which would make a protocol that lets most of its tasks time out look
fast). b_oltp's latency is over every transaction of the run, end minus
start as the run's summary takes it, read from the transactions' records in
the directory's runs.tar.gz (the summary itself holds p50, p90, p99 and the
maximum only).

From tau-bench/ (needs numpy and matplotlib):

    python plots/task8/plot_task8_hybrid_real.py
"""

from __future__ import annotations

import csv
import gzip
import json
import os
import sys
import tarfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plot_task8_paper as paper  # noqa: E402

PREFIX = "task8-hybrid-real-gpt-4o-dl100-skew-"
# Protocol, its directory's ending, its legend entry, color and marker.
PROTOCOLS = (
    ("plain", "pg-plain", "Plain", paper.COLOR["plain"], paper.MARKER["plain"]),
    ("long-ssi", "pg-long-ssi", "Long-SSI", paper.COLOR["long-ssi"], paper.MARKER["long-ssi"]),
    ("long-2pl", "mssql-long-2pl", "Long-2PL", paper.C["RED"], "v"),
    ("long-occ", "mssql-long-occ", "Long-OCC", paper.C["SKYS"], "X"),
)
NAMES = [name for name, *_ in PROTOCOLS]
LABELS = {name: label for name, _, label, _, _ in PROTOCOLS}
HS = [0, 0.25, 0.5, 0.75, 0.9, 1]
XLABEL = "Skewness (h)"


def quantile(values: list[float], q: float) -> float:
    """As task8_compare's: linear between the two nearest values."""

    ordered = sorted(values)
    position = q * (len(ordered) - 1)
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def oltp_latencies(directory, run: dict) -> list[float]:
    """The latency of each b_oltp transaction of a run, ms, from runs.tar.gz; checked
    against the percentiles the run's summary recorded."""

    member = f"runs/{run['method']}-{run['run_id']}.b_oltp_events.jsonl.gz"
    with tarfile.open(directory / "runs.tar.gz") as archive:
        lines = gzip.decompress(archive.extractfile(member).read()).decode().splitlines()
    events = [json.loads(line) for line in lines]
    latencies = [(e["end"] - e["start"]) * 1000.0 for e in events]
    summary = run["b_oltp_summary"]
    assert len(latencies) == summary["transactions"], member
    for name, q in (("p50", 0.5), ("p90", 0.9), ("p99", 0.99)):
        assert abs(quantile(latencies, q) - summary["latency_ms"][name]) < 0.01, (member, name)
    return latencies


def rows() -> list[dict]:
    """One row per protocol and h: the directory's sweep.csv row under the protocol's
    name, with the average and p95 latency of all its tasks (a timed-out one at the
    deadline) and of all its b_oltp transactions beside it."""

    out = []
    for name, ending, _, _, _ in PROTOCOLS:
        directory = paper.RESULTS / (PREFIX + ending)
        deadline = json.loads((directory / "config.json").read_text())["deadline_seconds"]
        oltp, tasks = {}, {}
        for text in (directory / "runs.jsonl").read_text().splitlines():
            run = json.loads(text)
            oltp[run["policy"]] = oltp_latencies(directory, run)
        for text in (directory / "requests.jsonl").read_text().splitlines():
            request = json.loads(text)
            latency = deadline if request["outcome"] == "timed_out" else request["latency"]
            tasks.setdefault(request["policy"], []).append(latency)
        for row in paper.sweep(PREFIX + ending):
            latencies, transactions = tasks[row["policy"]], oltp[row["policy"]]
            assert len(latencies) == int(row["requests"]), (name, row["policy"])
            out.append({
                **row, "method": name,
                "latency_all_mean_s": sum(latencies) / len(latencies),
                "latency_all_p95_s": quantile(latencies, 0.95),
                "oltp_transactions": len(transactions),
                "oltp_mean_ms": sum(transactions) / len(transactions),
                "oltp_p95_ms": quantile(transactions, 0.95),
            })
    return out


def table(data: list[dict], name: str) -> None:
    with open(paper.OUT / f"{name}.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["protocol", "h", "requests", "booked", "timed_out", "rejected", "llm_calls_per_task",
                         "avg_latency_s", "p95_latency_s", "oltp_txns_per_min", "oltp_transactions",
                         "oltp_avg_latency_ms", "oltp_p95_latency_ms"])
        for name_ in NAMES:
            for row in sorted((r for r in data if r["method"] == name_), key=paper.h_of):
                writer.writerow([LABELS[name_], f"{paper.h_of(row):g}", row["requests"], row["booked"],
                                 row["timed_out"], row["rejected"], row["reasoning_per_request"],
                                 f"{row['latency_all_mean_s']:.2f}", f"{row['latency_all_p95_s']:.2f}",
                                 row["b_oltp_tpm"], row["oltp_transactions"],
                                 f"{row['oltp_mean_ms']:.1f}", f"{row['oltp_p95_ms']:.1f}"])
    print(f"wrote figures/{name}.csv")


def main() -> None:
    paper.OUT.mkdir(parents=True, exist_ok=True)
    for name, _, _, color, marker in PROTOCOLS:  # in this process only
        paper.COLOR[name], paper.MARKER[name] = color, marker
    data = rows()
    style = dict(methods=NAMES, labels=LABELS)
    paper.line_figure(data, paper.h_of, lambda r: float(r["booked"]), "task8-hybrid-real-skew-booked",
                      XLABEL, "Booked Tasks (of 48)", xticks=HS, ylim=(0, 52), **style)
    paper.bar_figure(data, HS, paper.h_of, paper.calls, "task8-hybrid-real-skew-llm-calls",
                     XLABEL, "LLM Calls per Task", **style)
    paper.line_figure(data, paper.h_of, lambda r: r["latency_all_mean_s"], "task8-hybrid-real-skew-latency",
                      XLABEL, "Avg Latency (s)", xticks=HS, ylim=(0, 110), **style)
    paper.line_figure(data, paper.h_of, lambda r: r["latency_all_p95_s"], "task8-hybrid-real-skew-latency-p95",
                      XLABEL, "P95 Latency (s)", xticks=HS, ylim=(0, 110), **style)
    paper.line_figure(data, paper.h_of, lambda r: float(r["b_oltp_tpm"]), "task8-hybrid-real-skew-oltp-throughput",
                      XLABEL, "OLTP Throughput (Txns/min)", xticks=HS, ylim=(0, 70), **style)
    paper.line_figure(data, paper.h_of, lambda r: r["oltp_mean_ms"], "task8-hybrid-real-skew-oltp-latency",
                      XLABEL, "Avg OLTP Txn Latency (ms)", xticks=HS, logy=True, ylim=(1, 100000), **style)
    paper.line_figure(data, paper.h_of, lambda r: r["oltp_p95_ms"], "task8-hybrid-real-skew-oltp-latency-p95",
                      XLABEL, "P95 OLTP Txn Latency (ms)", xticks=HS, logy=True, ylim=(1, 100000), **style)
    table(data, "task8-hybrid-real-skew")


if __name__ == "__main__":
    main()
