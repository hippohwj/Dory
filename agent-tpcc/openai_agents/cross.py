"""
The TPC-C hybrid at fixed rates, after task 8's cross of five points
(tau-bench's stage hybrid-ol-cross): the agent's requests (tpcc_agents.py
--arrival-rate) and go-tpc's transactions (go-tpc-open --arrival-rate, see
go-tpc-open/) both sent at a fixed rate. This file runs each load alone
first, to find how fast each can be sent and still be served:

  python openai_agents/cross.py template
      the template database TEMPLATE (tpcc_cross_tpl): go-tpc's 20
      warehouses, loaded once
  python openai_agents/cross.py oltp RATE [RATE ...]
      go-tpc's transactions alone, RATE a second for --seconds (120) each,
      served by --threads (32) connections
  python openai_agents/cross.py agents METHOD RATE [RATE ...]
      the agent's requests alone, RATE a second for --seconds (300) each,
      skewness --skewness (1.5), each with --deadline (100) seconds from its
      arrival, on the mock model at 3 s a call
  python openai_agents/cross.py point AGENT_RATE OLTP_RATE [METHOD ...]
      a point of the cross: the agent's requests (AGENT_RATE a second) and
      go-tpc's transactions (OLTP_RATE a second) together, for each method
      (all four by default); one line a method in OUT/cross.jsonl
  python openai_agents/cross.py summarize OUT
      summary.md from OUT's oltp.jsonl, agents.jsonl and cross.jsonl

Before every run the run database DATABASE (tpcc_cross) is made again from
the template, with commits that do not wait for the log's flush
(synchronous_commit off on that database only), so every run starts from
the same data. The database is reached as psql reaches it (PGHOST, PGPORT,
PGUSER, PGPASSWORD). A run writes its logs into OUT (--out, by default
results/cross-<UTC time>) and one line into OUT/oltp.jsonl or
OUT/agents.jsonl; the CPU time the load's process used and the machine's
busy share are in the line, and the database server's when DB_CONTAINER
names its Docker container.

From agent-tpcc/, with the environment of the agent's runs (TPCC's Python
in PY, go-tpc-open on PATH or in GO_TPC_OPEN).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import resource
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).resolve().parent
TEMPLATE = os.environ.get("CROSS_TEMPLATE", "tpcc_cross_tpl")
DATABASE = os.environ.get("CROSS_DATABASE", "tpcc_cross")
WAREHOUSES = 20
METHODS = ("nocc", "postgres", "dory", "dory-c2")

# A go-tpc line: "[Summary] NEW_ORDER - Takes(s): 120.0, Count: 1, ..., Max(ms): 3.1"
LINE = re.compile(r"\[(Current|Summary)\] (\S+)\s+- (.*)$")


# ============================================================
# The database
# ============================================================

def connect(database: str = "postgres"):
    import psycopg

    return psycopg.connect(dbname=database, autocommit=True)


def reset() -> float:
    """DATABASE made again from TEMPLATE; the seconds it took."""

    begin = time.perf_counter()
    with connect() as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{DATABASE}" WITH (FORCE)')
        conn.execute(f'CREATE DATABASE "{DATABASE}" TEMPLATE "{TEMPLATE}" STRATEGY FILE_COPY')
        conn.execute(f'ALTER DATABASE "{DATABASE}" SET synchronous_commit = off')
    return time.perf_counter() - begin


# The orders go-tpc's load writes in each district (o_id 1 to CUSTOMERS); the stock counters start at 0.
CUSTOMERS = 3000

# TPC-C's consistency conditions 2 to 4 (clause 3.3.2) and the stock counters, as agent-tpcc's repro/checks.py
# has them: an order ID taken twice or skipped, an order without all of its lines, a stock update lost or applied
# twice. Each query returns the rows that fail.
CONSISTENCY = (
    ("condition 2", """
        SELECT d_w_id, d_id, d_next_o_id, o.m, n.m FROM district
        LEFT JOIN (SELECT o_w_id, o_d_id, max(o_id) m FROM orders GROUP BY 1, 2) o
          ON o.o_w_id = d_w_id AND o.o_d_id = d_id
        LEFT JOIN (SELECT no_w_id, no_d_id, max(no_o_id) m FROM new_order GROUP BY 1, 2) n
          ON n.no_w_id = d_w_id AND n.no_d_id = d_id
        WHERE NOT (d_next_o_id - 1 = o.m AND o.m = n.m)"""),
    ("condition 3", """
        SELECT no_w_id, no_d_id, max(no_o_id) - min(no_o_id) + 1, count(*) FROM new_order
        GROUP BY 1, 2 HAVING max(no_o_id) - min(no_o_id) + 1 <> count(*)"""),
    ("condition 4", """
        SELECT o.w, o.d, o.n, l.n FROM (SELECT o_w_id w, o_d_id d, sum(o_ol_cnt) n FROM orders GROUP BY 1, 2) o
        LEFT JOIN (SELECT ol_w_id w, ol_d_id d, count(*) n FROM order_line GROUP BY 1, 2) l
          ON l.w = o.w AND l.d = o.d
        WHERE l.n IS DISTINCT FROM o.n"""),
    ("stock counters", f"""
        SELECT s.*, l.* FROM (SELECT sum(s_ytd) ytd, sum(s_order_cnt) orders, sum(s_remote_cnt) remote FROM stock) s,
        (SELECT coalesce(sum(ol_quantity), 0) ytd, count(*) orders,
                count(*) FILTER (WHERE ol_supply_w_id <> ol_w_id) remote
         FROM order_line WHERE ol_o_id > {CUSTOMERS}) l
        WHERE (s.ytd, s.orders, s.remote) <> (l.ytd, l.orders, l.remote)"""),
)


def consistency(database: str = DATABASE) -> dict[str, Any]:
    """The run database's consistency after a run: the problems found (none: it passed) and the seconds it took."""

    begin = time.perf_counter()
    problems = []
    with connect(database) as conn:
        for name, sql in CONSISTENCY:
            for row in conn.execute(sql).fetchall()[:5]:
                problems.append(f"{name}: {list(row)}")
    return {"problems": problems, "seconds": round(time.perf_counter() - begin, 1)}


def go_tpc(*args: str, database: str) -> list[str]:
    """go-tpc-open's command line; the password goes in GO_TPC_PASSWORD, not here."""

    return [os.environ.get("GO_TPC_OPEN", "go-tpc-open"), *args, "-d", "postgres",
            "-H", os.environ.get("PGHOST", "127.0.0.1"), "-P", os.environ.get("PGPORT", "5432"),
            "-U", os.environ.get("PGUSER", os.environ.get("USER", "postgres")), "-D", database,
            "--conn-params", "sslmode=disable", "--warehouses", str(WAREHOUSES)]


def go_tpc_env() -> dict[str, str]:
    env = dict(os.environ)
    if "PGPASSWORD" in env:
        env["GO_TPC_PASSWORD"] = env["PGPASSWORD"]
    return env


def template(args: argparse.Namespace) -> None:
    """TEMPLATE: an empty database, go-tpc's prepare (20 warehouses), VACUUM ANALYZE."""

    with connect() as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{TEMPLATE}" WITH (FORCE)')
        conn.execute(f'CREATE DATABASE "{TEMPLATE}"')
    subprocess.run(go_tpc("tpcc", "prepare", "-T", str(args.threads), database=TEMPLATE),
                   env=go_tpc_env(), check=True)
    with connect(TEMPLATE) as conn:
        # A parallel VACUUM needs more shared memory than a container's /dev/shm has by default (64 MB).
        conn.execute("SET max_parallel_maintenance_workers = 0")
        conn.execute("VACUUM ANALYZE")
        size = conn.execute("SELECT pg_size_pretty(pg_database_size(current_database()))").fetchone()[0]
    print(f"template {TEMPLATE}: {size}", flush=True)


# ============================================================
# What a run used
# ============================================================

def machine_ticks() -> tuple[int, int]:
    """(busy, total) jiffies of the machine, from /proc/stat."""

    fields = [int(x) for x in Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:]]
    idle = fields[3] + (fields[4] if len(fields) > 4 else 0)
    return sum(fields) - idle, sum(fields)


def container_usage() -> Optional[float]:
    """CPU seconds the database's container has used, when DB_CONTAINER names it."""

    name = os.environ.get("DB_CONTAINER")
    if not name:
        return None
    try:
        cid = subprocess.run(["docker", "inspect", "--format", "{{.Id}}", name], capture_output=True,
                             text=True, check=True).stdout.strip()
        stat = Path(f"/sys/fs/cgroup/system.slice/docker-{cid}.scope/cpu.stat").read_text()
    except (OSError, subprocess.CalledProcessError):
        return None
    return int(re.search(r"usage_usec (\d+)", stat).group(1)) / 1e6


class Usage:
    """The CPU a run used: its child process's, the machine's busy share, the database's."""

    def __enter__(self) -> "Usage":
        self.wall = time.perf_counter()
        self.children = resource.getrusage(resource.RUSAGE_CHILDREN)
        self.ticks = machine_ticks()
        self.db = container_usage()
        return self

    def __exit__(self, *exc: Any) -> None:
        wall = time.perf_counter() - self.wall
        children = resource.getrusage(resource.RUSAGE_CHILDREN)
        busy, total = machine_ticks()
        db = container_usage()
        cpu = (children.ru_utime - self.children.ru_utime) + (children.ru_stime - self.children.ru_stime)
        self.result = {
            "wall_s": round(wall, 1),
            "client_cores": round(cpu / wall, 2) if wall > 0 else None,
            "machine_busy": round((busy - self.ticks[0]) / max(1, total - self.ticks[1]), 3),
            "machine_cores": os.cpu_count(),
            "db_cores": round((db - self.db) / wall, 2) if db is not None and self.db is not None else None,
        }


# ============================================================
# go-tpc alone
# ============================================================

def parse_fields(text: str) -> dict[str, float]:
    """'Takes(s): 1.0, Count: 5, ...' as {'takes_s': 1.0, 'count': 5.0, ...}."""

    out = {}
    for part in text.split(", "):
        if ": " not in part:
            continue
        key, value = part.split(": ", 1)
        key = key.lower().replace("(s)", "_s").replace("(ms)", "_ms").replace(" ", "_").replace(".", "")
        try:
            out[key] = float(value)
        except ValueError:
            pass
    return out


def parse_gotpc(text: str) -> dict[str, Any]:
    """go-tpc-open's output: its summary per operation, tpmC and tpmTotal, the queue over the run."""

    summary: dict[str, dict[str, float]] = {}
    queue = []
    tpm: dict[str, float] = {}
    for raw in text.splitlines():
        m = LINE.search(raw)
        if m:
            kind, op, fields = m.group(1), m.group(2), parse_fields(m.group(3))
            if kind == "Summary":
                summary[op] = fields
            elif op == "OPEN_LOOP":
                queue.append(int(fields.get("queue", 0)))
            continue
        t = re.search(r"tpmC: ([\d.]+), tpmTotal: ([\d.]+)", raw)
        if t:
            tpm = {"tpmC": float(t.group(1)), "tpmTotal": float(t.group(2))}
    return {"summary": summary, "queue": queue, **tpm}


def oltp_line(rate: float, threads: int, seconds: int, parsed: dict[str, Any]) -> dict[str, Any]:
    s = parsed["summary"]
    open_loop = s.get("OPEN_LOOP", {})
    response = s.get("RESPONSE", {})
    errors = int(s.get("RESPONSE_ERR", {}).get("count", 0))
    arrived = int(open_loop.get("arrived", 0))
    done = int(open_loop.get("done", 0))
    queue = parsed["queue"]
    return {
        "rate": rate, "threads": threads, "seconds": seconds,
        "arrived": arrived, "done": done, "unfinished": int(open_loop.get("unfinished", 0)),
        "done_per_second": round(done / seconds, 1) if seconds else None,
        "committed_per_second": round((done - errors) / seconds, 1) if seconds else None,
        "done_share": round(done / arrived, 4) if arrived else None,
        "errors": errors,
        "response_ms": {k: response.get(k) for k in ("avg_ms", "95th_ms", "99th_ms", "max_ms")},
        "queue_wait_ms": {k: s.get("QUEUE_WAIT", {}).get(k) for k in ("avg_ms", "95th_ms", "max_ms")},
        "queue_max": max(queue) if queue else None,
        "queue_last": queue[-1] if queue else None,
        "lag_max_ms": open_loop.get("lag_max_ms"),
        "tpmC": parsed.get("tpmC"), "tpmTotal": parsed.get("tpmTotal"),
        "kinds": {op: int(v.get("count", 0)) for op, v in s.items()
                  if op not in ("OPEN_LOOP", "QUEUE_WAIT", "RESPONSE", "RESPONSE_ERR")},
    }


def oltp(args: argparse.Namespace) -> None:
    out = output(args)
    for rate in args.rates:
        name = f"oltp-o{rate:g}"
        reset_s = reset()
        log = out / f"{name}.gotpc.log"
        command = go_tpc("tpcc", "run", "-T", str(args.threads), "--arrival-rate", f"{rate:g}",
                         "--time", f"{args.seconds}s", "--interval", "1s", "--ignore-error", "--silence",
                         database=DATABASE)
        print(f"[{stamp()}] {name}: {args.seconds} s, {args.threads} threads (reset {reset_s:.0f} s)", flush=True)
        with Usage() as usage, log.open("w") as f:
            subprocess.run(command, env=go_tpc_env(), stdout=f, stderr=subprocess.STDOUT, check=False)
        line = {"run": name, **oltp_line(rate, args.threads, args.seconds, parse_gotpc(log.read_text())),
                "usage": usage.result, "reset_s": round(reset_s, 1)}
        append(out / "oltp.jsonl", line)
        print(f"[{stamp()}] {name}: arrived {line['arrived']}, done {line['done']} ({line['done_per_second']}/s), "
              f"unfinished {line['unfinished']}, response avg/p95 {line['response_ms']['avg_ms']}/"
              f"{line['response_ms']['95th_ms']} ms, client {usage.result['client_cores']} cores, "
              f"machine {usage.result['machine_busy']:.0%}", flush=True)


# ============================================================
# The agent alone
# ============================================================

def quantile(values: list[float], q: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, int(round(q * len(ordered))) - 1))]


def p95(values: list[float]) -> Optional[float]:
    return quantile(values, 0.95)


def agent_line(summary: dict[str, Any], records: list[dict[str, Any]],
               deadline: Optional[float] = None) -> dict[str, Any]:
    """A run of the agent, measured as task 8's cross measures its requests (the window: the arrivals' time)."""

    stats = summary["open_loop"]
    window = stats["measurement_duration_s"]
    deadline = summary.get("deadline_seconds") or deadline
    ended = [r for r in records if r["finished_s"] <= window]
    succeeded = [r for r in ended if r["status"] == "SUCCESS"]
    latencies = [r["end_to_end_latency_s"] for r in records]
    # As task 8's cross: a request that timed out counts as its deadline (Dory checks it between steps only).
    capped = [min(x, deadline) if deadline and r.get("timed_out") else x for x, r in zip(latencies, records)]
    calls_ended = sum(r["model_calls"] for r in ended)
    tools_ended = sum(sum(r.get("tool_calls", {}).values()) for r in ended)
    aborts_ended = sum(aborts(r) for r in ended)
    # From 60 s on: the first requests' time (about 15 s) only fills the pipeline.
    in_progress = [(t, sum(1 for r in records if r["scheduled_s"] <= t < r["finished_s"]))
                   for t in range(60, int(window) + 1, 5)]
    transactions = stats.get("transactions_in_window")
    return {
        "rate": stats["arrival_rate_target"], "seconds": window,
        "offered_per_min": round(stats["arrival_rate_target"] * 60, 2),
        "planned": stats["planned_arrivals"], "submitted": stats["submitted_arrivals"],
        "missed": stats["missed_arrivals"],
        "dispatch_lag_max_s": (stats.get("dispatch_lag_seconds") or {}).get("max"),
        "completed_per_min": round(len(ended) / window * 60, 2),
        "succeeded_per_min": round(len(succeeded) / window * 60, 2),
        "succeeded": sum(r["status"] == "SUCCESS" for r in records),
        "failed": sum(r["status"] != "SUCCESS" for r in records),
        "timed_out": sum(bool(r.get("timed_out")) for r in records),
        "success_share": round(sum(r["status"] == "SUCCESS" for r in records) / len(records), 4) if records else None,
        "latency_s": {"avg": round(sum(latencies) / len(latencies), 2) if latencies else None,
                      "p95": round(p95(latencies), 2) if latencies else None},
        "latency_capped_s": {"avg": round(sum(capped) / len(capped), 2) if capped else None,
                             "p95": round(p95(capped), 2) if capped else None,
                             "p99": round(quantile(capped, 0.99), 2) if capped else None},
        "success_latency_s": {"avg": round(sum(r["end_to_end_latency_s"] for r in succeeded) / len(succeeded), 2)
                              if succeeded else None,
                              "p95": round(p95([r["end_to_end_latency_s"] for r in succeeded]), 2)
                              if succeeded else None},
        "model_calls_per_success": round(calls_ended / len(succeeded), 2) if succeeded else None,
        "tool_calls_per_success": round(tools_ended / len(succeeded), 2) if succeeded else None,
        "aborts_per_success": round(aborts_ended / len(succeeded), 2) if succeeded else None,
        "backlog_growth": growth(in_progress, stats["arrival_rate_target"]),
        "transactions": transactions,
        "transactions_per_success": round(transactions["count"] / len(succeeded), 2)
        if transactions and succeeded else None,
        "model_calls_per_request": summary.get("model_calls_per_request"),
        "peak_active": stats.get("peak_active_in_window"),
        "drain_s": round(stats.get("drain_seconds", 0), 1),
        "dory": summary.get("dory"),
        "errors": summary.get("dory_errors") or summary.get("attempt_errors"),
    }


def agent_env(args: argparse.Namespace) -> dict[str, str]:
    env = dict(os.environ)
    env.update({"MOCK_LLM": "1", "MOCK_LLM_DELAY": f"{args.model_seconds:g}", "MOCK_WAREHOUSES": str(WAREHOUSES),
                "OPENAI_MODEL": "mock-tpcc", "TPCC_DATABASE_URL": f"postgresql+psycopg:///{DATABASE}"})
    env.pop("TPCC_EARLY_VALIDATION", None)
    return env


def agent_command(args: argparse.Namespace, method: str, rate: float, out: Path, name: str) -> list[str]:
    return [os.environ.get("PY", sys.executable), "-u", str(HERE / "tpcc_agents.py"), "--method", method,
            "--arrival-rate", f"{rate:g}", "--duration", str(args.seconds),
            "--max-inflight", str(args.max_inflight), "--skewness", f"{args.skewness:g}",
            "--seed", str(args.seed), "--deadline", f"{args.deadline:g}",
            "--out", str(out / f"{name}.summary.json"), "--records", str(out / f"{name}.records.jsonl"),
            "--transactions", str(out / f"{name}.transactions.csv")]


def aborts(record: dict[str, Any]) -> int:
    """What a request lost to conflicts: the baselines' failed attempts, Dory's failed validates (conflicts, deviations)."""

    if "dory" in record:
        return record["dory"].get("conflicts", 0) + record["dory"].get("deviations", 0)
    return len(record.get("attempt_history", []))


def growth(samples: list[tuple[float, float]], rate: float) -> Optional[float]:
    """The least-squares slope of a backlog over time, as a share of the arrival rate (task 8's backlog growth)."""

    if len(samples) < 3 or not rate:
        return None
    n = len(samples)
    mx = sum(x for x, _ in samples) / n
    my = sum(y for _, y in samples) / n
    sxx = sum((x - mx) ** 2 for x, _ in samples)
    slope = sum((x - mx) * (y - my) for x, y in samples) / sxx if sxx else 0.0
    return round(slope / rate, 4)


def agents(args: argparse.Namespace) -> None:
    out = output(args)
    env = agent_env(args)
    for rate in args.rates:
        name = f"agents-{args.method}-a{rate:g}"
        reset_s = reset()
        command = agent_command(args, args.method, rate, out, name)
        print(f"[{stamp()}] {name}: {args.seconds} s, skewness {args.skewness:g}, deadline {args.deadline:g} s "
              f"(reset {reset_s:.0f} s)", flush=True)
        with Usage() as usage, (out / f"{name}.agent.log").open("w") as f:
            done = subprocess.run(command, env=env, stdout=f, stderr=subprocess.STDOUT, check=False)
        if done.returncode != 0:
            print(f"[{stamp()}] {name}: exit {done.returncode}, see {name}.agent.log", flush=True)
            continue
        summary = json.loads((out / f"{name}.summary.json").read_text())
        records = [json.loads(x) for x in (out / f"{name}.records.jsonl").read_text().splitlines() if x]
        line = {"run": name, "method": args.method, "skewness": args.skewness, "deadline_s": args.deadline,
                "model_seconds": args.model_seconds, **agent_line(summary, records, args.deadline),
                "usage": usage.result, "reset_s": round(reset_s, 1)}
        append(out / "agents.jsonl", line)
        print(f"[{stamp()}] {name}: submitted {line['submitted']}/{line['planned']}, succeeded {line['succeeded']}, "
              f"timed out {line['timed_out']}, completed {line['completed_per_min']}/min of "
              f"{line['offered_per_min']}, latency avg/p95 {line['latency_s']['avg']}/{line['latency_s']['p95']} s, "
              f"client {usage.result['client_cores']} cores, machine {usage.result['machine_busy']:.0%}", flush=True)
        if args.stop_when_behind and behind(line):
            print(f"[{stamp()}] {args.method} is behind at {rate:g} a second: no higher rate", flush=True)
            break


def behind(line: dict[str, Any]) -> bool:
    """The agent did not keep up: under 90% of its requests placed, or the client missed 1% of the arrivals."""

    return (line["success_share"] or 0) < 0.9 or line["missed"] > 0.01 * line["planned"]


# ============================================================
# A point of the cross: both loads together
# ============================================================

class Child:
    """A process whose output is read line by line, each line written to a log with the time it came."""

    def __init__(self, command: list[str], env: dict[str, str], log: Path, marker: Optional[str] = None) -> None:
        self.log = log.open("w")
        self.marker = marker
        self.seen = threading.Event()
        self.marker_epoch: Optional[float] = None
        self.process = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.started_epoch = time.time()
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self) -> None:
        for line in self.process.stdout:
            now = time.time()
            self.log.write(f"{now:.3f} {line}")
            if self.marker and not self.seen.is_set() and self.marker in line:
                self.marker_epoch = now
                self.seen.set()
        self.log.flush()

    def wait(self) -> tuple[int, float]:
        """Its exit status and the CPU seconds it used."""

        _, status, usage = os.wait4(self.process.pid, 0)
        self.process.returncode = os.waitstatus_to_exitcode(status)
        self.reader.join()
        self.log.close()
        return self.process.returncode, usage.ru_utime + usage.ru_stime

    def kill(self) -> None:
        if self.process.poll() is None:
            self.process.kill()


def stamped(text: str) -> list[tuple[float, str, dict[str, float]]]:
    """go-tpc's stamped [Current] lines: (epoch, operation, fields)."""

    out = []
    for raw in text.splitlines():
        stamp_, _, rest = raw.partition(" ")
        m = LINE.search(rest)
        if m and m.group(1) == "Current":
            try:
                out.append((float(stamp_), m.group(2), parse_fields(m.group(3))))
            except ValueError:
                pass
    return out


def timeline(begin: float, seconds: int, current: list[tuple[float, str, dict[str, float]]],
             records: list[dict[str, Any]], step: int = 5) -> list[dict[str, Any]]:
    """5 s steps from the agent's start: go-tpc's done, arrived and queue; the requests arrived, ended, placed, in progress."""

    rows = []
    end = max([seconds] + [int(r["finished_s"]) + 1 for r in records])
    for lo in range(0, end, step):
        hi = lo + step
        inside = [(op, f) for at, op, f in current if lo < at - begin <= hi]
        queue = [f.get("queue", 0) for op, f in inside if op == "OPEN_LOOP"]
        rows.append({
            "t_s": hi,
            "oltp_done": int(sum(f.get("count", 0) for op, f in inside if op in ("RESPONSE", "RESPONSE_ERR"))),
            "oltp_arrived": int(sum(f.get("arrived", 0) for op, f in inside if op == "OPEN_LOOP")),
            "oltp_queue": int(queue[-1]) if queue else None,
            "agent_arrived": sum(1 for r in records if lo <= r["scheduled_s"] < hi),
            "agent_ended": sum(1 for r in records if lo <= r["finished_s"] < hi),
            "agent_placed": sum(1 for r in records if lo <= r["finished_s"] < hi and r["status"] == "SUCCESS"),
            "agent_in_progress": sum(1 for r in records if r["scheduled_s"] <= hi < r["finished_s"]),
        })
    return rows


def point(args: argparse.Namespace) -> None:
    out = output(args)
    env = agent_env(args)
    for method in args.methods:
        name = f"cross-{method}-a{args.agent_rate:g}-o{args.oltp_rate:g}"
        reset_s = reset()
        print(f"[{stamp()}] {name}: {args.seconds} s, agent {args.agent_rate * 60:g}/min, OLTP {args.oltp_rate:g}/s "
              f"(reset {reset_s:.0f} s)", flush=True)
        with Usage() as usage:
            agent = Child(agent_command(args, method, args.agent_rate, out, name), env, out / f"{name}.agent.log",
                          marker="[MEASUREMENT START]")
            if not agent.seen.wait(300):
                agent.kill()
                agent.wait()
                print(f"[{stamp()}] {name}: the agent did not start, see {name}.agent.log", flush=True)
                continue
            go = Child(go_tpc("tpcc", "run", "-T", str(args.threads), "--arrival-rate", f"{args.oltp_rate:g}",
                              "--time", f"{args.seconds}s", "--interval", "1s", "--ignore-error", "--silence",
                              database=DATABASE), go_tpc_env(), out / f"{name}.gotpc.log")
            go_status, go_cpu = go.wait()
            agent_status, agent_cpu = agent.wait()
        if agent_status != 0:
            print(f"[{stamp()}] {name}: agent exit {agent_status}, see {name}.agent.log", flush=True)
            continue
        checked = consistency()
        summary = json.loads((out / f"{name}.summary.json").read_text())
        records = [json.loads(x) for x in (out / f"{name}.records.jsonl").read_text().splitlines() if x]
        text = (out / f"{name}.gotpc.log").read_text()
        begin = summary["open_loop"]["measurement_start_epoch"]
        current = stamped(text)
        queue = [(at - go.started_epoch, f.get("queue", 0)) for at, op, f in current if op == "OPEN_LOOP"]
        oltp_part = oltp_line(args.oltp_rate, args.threads, args.seconds, parse_gotpc(text))
        oltp_part["backlog_growth"] = growth(queue, args.oltp_rate)
        rows = timeline(begin, args.seconds, current, records)
        with (out / f"{name}.timeline.csv").open("w") as f:
            f.write(",".join(rows[0]) + "\n")
            for row in rows:
                f.write(",".join("" if v is None else str(v) for v in row.values()) + "\n")
        line = {"run": name, "method": method, "agent_rate": args.agent_rate, "oltp_rate": args.oltp_rate,
                "skewness": args.skewness, "deadline_s": args.deadline, "model_seconds": args.model_seconds,
                "seconds": args.seconds, "oltp_start_offset_s": round(go.started_epoch - begin, 3),
                "go_tpc_exit": go_status, "agent": agent_line(summary, records, args.deadline), "oltp": oltp_part,
                "usage": {**usage.result, "agent_cores": round(agent_cpu / usage.result["wall_s"], 2),
                          "go_tpc_cores": round(go_cpu / usage.result["wall_s"], 2)},
                "consistency": checked, "reset_s": round(reset_s, 1)}
        append(out / "cross.jsonl", line)
        a, o = line["agent"], line["oltp"]
        print(f"[{stamp()}] {name}: agent placed {a['succeeded']}/{a['submitted']} ({a['succeeded_per_min']}/min), "
              f"timed out {a['timed_out']}, latency avg/p95 {a['latency_capped_s']['avg']}/{a['latency_capped_s']['p95']} s; "
              f"OLTP done {o['done_per_second']}/s of {args.oltp_rate:g}, unfinished {o['unfinished']}, "
              f"response avg/p95 {o['response_ms']['avg_ms']}/{o['response_ms']['95th_ms']} ms; "
              f"offset {line['oltp_start_offset_s']} s; consistency "
              f"{'ok' if not checked['problems'] else checked['problems']} ({checked['seconds']} s)", flush=True)


# ============================================================
# The summary
# ============================================================

def read_lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text().splitlines() if x] if path.exists() else []


def summary_md(out: Path) -> str:
    rows = ["# Each load alone", ""]
    oltp_rows = read_lines(out / "oltp.jsonl")
    if oltp_rows:
        rows += ["## go-tpc's transactions alone", "",
                 "| rate /s | threads | done /s | done share | unfinished | response avg / P95 ms | queue max |"
                 " client cores | DB cores | machine busy |",
                 "|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|"]
        for r in sorted(oltp_rows, key=lambda r: (r["threads"], r["rate"])):
            u = r["usage"]
            rows.append(f"| {r['rate']:g} | {r['threads']} | {r['done_per_second']} | {r['done_share']:.2%} | "
                        f"{r['unfinished']} | {r['response_ms']['avg_ms']} / {r['response_ms']['95th_ms']} | "
                        f"{r['queue_max']} | {u['client_cores']} | {u['db_cores']} | {u['machine_busy']:.0%} |")
        rows.append("")
    agent_rows = read_lines(out / "agents.jsonl")
    if agent_rows:
        rows += ["## The agent's requests alone", "",
                 "| method | offered /min | completed /min | succeeded | timed out | latency avg / P95 s |"
                 " model calls a success | submitted | client cores | machine busy |",
                 "|---|---:|---:|---:|---:|---|---:|---:|---:|---:|"]
        order = {m: i for i, m in enumerate(METHODS)}
        for r in sorted(agent_rows, key=lambda r: (order.get(r["method"], 9), r["rate"])):
            u = r["usage"]
            rows.append(f"| {r['method']} | {r['rate'] * 60:g} | {r['completed_per_min']} | "
                        f"{r['succeeded']} of {r['submitted']} | {r['timed_out']} | {r['latency_s']['avg']} / "
                        f"{r['latency_s']['p95']} | {r['model_calls_per_success']} | {r['submitted']} of "
                        f"{r['planned']} | {u['client_cores']} | {u['machine_busy']:.0%} |")
        rows.append("")
    cross_rows = read_lines(out / "cross.jsonl")
    if cross_rows:
        rows += ["## The cross: both loads together", "",
                 "| method | agent /min | OLTP /s | placed /min | placed | timed out | latency avg / P95 s |"
                 " model calls a success | aborts a success | OLTP done /s | OLTP unfinished |"
                 " OLTP response avg / P95 ms | agent cores | DB cores |",
                 "|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---|---:|---:|"]
        order = {m: i for i, m in enumerate(METHODS)}
        for r in sorted(cross_rows, key=lambda r: (r["agent_rate"], r["oltp_rate"], order.get(r["method"], 9))):
            a, o, u = r["agent"], r["oltp"], r["usage"]
            rows.append(f"| {r['method']} | {r['agent_rate'] * 60:g} | {r['oltp_rate']:g} | {a['succeeded_per_min']} | "
                        f"{a['succeeded']} of {a['submitted']} | {a['timed_out']} | {a['latency_capped_s']['avg']} / "
                        f"{a['latency_capped_s']['p95']} | {a['model_calls_per_success']} | "
                        f"{a['aborts_per_success']} | {o['done_per_second']} | {o['unfinished']} | "
                        f"{o['response_ms']['avg_ms']} / {o['response_ms']['95th_ms']} | {u['agent_cores']} | "
                        f"{u['db_cores']} |")
        rows.append("")
    return "\n".join(rows)


def summarize(args: argparse.Namespace) -> None:
    out = Path(args.out_dir)
    text = summary_md(out)
    (out / "summary.md").write_text(text + "\n")
    print(text)


# ============================================================

def stamp() -> str:
    return time.strftime("%H:%M:%S", time.gmtime())


def append(path: Path, line: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def output(args: argparse.Namespace) -> Path:
    out = Path(args.out or HERE / "results" / time.strftime("cross-%Y%m%dT%H%M%SZ", time.gmtime()))
    out.mkdir(parents=True, exist_ok=True)
    config = {k: v for k, v in vars(args).items() if k not in ("func", "out")}
    append(out / "config.jsonl", {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                  "template": TEMPLATE, "database": DATABASE, "warehouses": WAREHOUSES, **config})
    print(f"output {out}", flush=True)
    return out


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(required=True)

    p = commands.add_parser("template", help="load the template database")
    p.add_argument("--threads", type=int, default=8, help="go-tpc's threads for the load")
    p.set_defaults(func=template)

    p = commands.add_parser("oltp", help="go-tpc's transactions alone at fixed rates")
    p.add_argument("rates", type=float, nargs="+", help="transactions a second")
    p.add_argument("--threads", type=int, default=32, help="go-tpc-open's connections (-T)")
    p.add_argument("--seconds", type=int, default=120, help="a rate's time")
    p.add_argument("--out", default=None)
    p.set_defaults(func=oltp)

    p = commands.add_parser("agents", help="the agent's requests alone at fixed rates")
    p.add_argument("method", choices=METHODS)
    p.add_argument("rates", type=float, nargs="+", help="requests a second")
    p.add_argument("--seconds", type=int, default=300, help="a rate's arrivals")
    p.add_argument("--skewness", type=float, default=1.5)
    p.add_argument("--deadline", type=float, default=100.0, help="seconds a request has from its arrival")
    p.add_argument("--model-seconds", type=float, default=3.0, help="the mock model's time a call")
    p.add_argument("--max-inflight", type=int, default=128)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--stop-when-behind", action="store_true",
                   help="no higher rate once a rate is behind (under 90%% placed, or 1%% of arrivals missed)")
    p.add_argument("--out", default=None)
    p.set_defaults(func=agents)

    p = commands.add_parser("point", help="a point of the cross: both loads together, for each method")
    p.add_argument("agent_rate", type=float, help="the agent's requests a second")
    p.add_argument("oltp_rate", type=float, help="go-tpc's transactions a second")
    p.add_argument("methods", nargs="*", default=list(METHODS), metavar="METHOD",
                   help=f"of {', '.join(METHODS)} (all by default)")
    p.add_argument("--seconds", type=int, default=300, help="both loads' arrivals")
    p.add_argument("--threads", type=int, default=32, help="go-tpc-open's connections (-T)")
    p.add_argument("--skewness", type=float, default=1.5)
    p.add_argument("--deadline", type=float, default=100.0, help="seconds a request has from its arrival")
    p.add_argument("--model-seconds", type=float, default=3.0, help="the mock model's time a call")
    p.add_argument("--max-inflight", type=int, default=128)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--out", default=None)
    p.set_defaults(func=point)

    p = commands.add_parser("summarize", help="summary.md from a directory's lines")
    p.add_argument("out_dir")
    p.set_defaults(func=summarize)

    args = parser.parse_args(argv)
    for rate in getattr(args, "rates", []) + [getattr(args, "agent_rate", 1), getattr(args, "oltp_rate", 1)]:
        if not rate > 0:
            parser.error("a rate must be positive")
    if getattr(args, "methods", None) is not None:
        bad = [m for m in args.methods if m not in METHODS]
        if bad:
            parser.error(f"unknown methods {bad}")
        args.methods = args.methods or list(METHODS)
    return args


def main(argv: Optional[list[str]] = None) -> None:
    args = parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
