"""
Samples SSI's predicate locks (SIReadLock in pg_locks) on the task 8
business database while a run goes on, for task8_compare's output beside
it: once per --interval, the locks per relation and granularity (relation,
page, tuple) and how many serializable transactions hold them, one JSON
line per sample. It reads pg_locks and pg_stat_activity only, in
autocommit, so it takes no predicate locks itself. task8_compare resets the
business database before each method, so the sampler reconnects when its
database goes away.

From tau-bench/, beside a task8_compare run (stop it with SIGTERM or
Ctrl-C):

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m premise_bench.task8_locks sample --output results/RUN/locks.jsonl

    ... python -m premise_bench.task8_locks summarize results/RUN/locks.jsonl
"""

from __future__ import annotations

import argparse
import json
import signal
import statistics
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from premise_bench import task8_common as common


# Per relation and granularity: lock entries, the transactions holding
# them, the objects (relation, page or tuple) locked, and the most holders
# one object has (a page many transactions read is where an insert into it
# conflicts with all of them).
LOCKS = sa.text("""
    WITH l AS (
        SELECT relation, locktype, page, tuple, virtualtransaction
        FROM pg_locks
        WHERE mode = 'SIReadLock'
          AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
    ), o AS (
        SELECT relation, locktype, count(*) AS holders
        FROM l
        GROUP BY relation, locktype, page, tuple
    )
    SELECT c.relname, x.locktype, x.locks, x.xacts, y.objects, y.most_shared
    FROM (
        SELECT relation, locktype, count(*) AS locks,
               count(DISTINCT virtualtransaction) AS xacts
        FROM l GROUP BY 1, 2
    ) x
    JOIN (
        SELECT relation, locktype, count(*) AS objects, max(holders) AS most_shared
        FROM o GROUP BY 1, 2
    ) y USING (relation, locktype)
    LEFT JOIN pg_class c ON c.oid = x.relation
    ORDER BY 1, 2
""")

ACTIVITY = sa.text("""
    SELECT count(*) FILTER (WHERE state <> 'idle') AS busy,
           count(*) FILTER (WHERE xact_start IS NOT NULL) AS in_xact
    FROM pg_stat_activity
    WHERE datname = current_database() AND backend_type = 'client backend'
      AND pid <> pg_backend_pid()
""")


def sample(output: Path, interval: float) -> None:
    """Append a sample to output every interval seconds until SIGTERM or SIGINT."""

    stopping = False

    def stop(*_: Any) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    engine = sa.create_engine(
        common.database_url(common.TASK8_DATABASE),
        isolation_level="AUTOCOMMIT",
        pool_size=1,
        max_overflow=0,
        connect_args={"application_name": "task8_locks"},
    )
    conn: sa.Connection | None = None
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with output.open("a") as f:
            while not stopping:
                now = time.time()
                record: dict[str, Any] = {"wall": now}
                try:
                    if conn is None:
                        conn = engine.connect()
                    rows = conn.execute(LOCKS).all()
                    busy, in_xact = conn.execute(ACTIVITY).one()
                    record.update(
                        busy=busy,
                        in_xact=in_xact,
                        locks=[
                            {"rel": r.relname, "type": r.locktype, "locks": r.locks, "xacts": r.xacts,
                             "objects": r.objects, "most_shared": r.most_shared}
                            for r in rows
                        ],
                    )
                except sa.exc.DBAPIError as e:
                    # The database is dropped and created again between methods.
                    record["error"] = str(e.orig)[:200]
                    if conn is not None:
                        conn.invalidate()
                        conn.close()
                    conn = None
                    engine.dispose()
                f.write(json.dumps(record) + "\n")
                f.flush()
                time.sleep(max(0.0, interval - (time.time() - now)))
    finally:
        if conn is not None:
            conn.close()
        engine.dispose()


def summarize(path: Path, start: float | None = None, end: float | None = None) -> list[dict[str, Any]]:
    """
    Per relation and granularity over the samples in [start, end): mean and
    peak locks and holders, and (in samples that have them) the peak
    holders of one object.
    """

    locks: dict[tuple[str, str], list[int]] = defaultdict(list)
    xacts: dict[tuple[str, str], list[int]] = defaultdict(list)
    shared: dict[tuple[str, str], list[int]] = defaultdict(list)
    samples = 0
    for line in path.read_text().splitlines():
        record = json.loads(line)
        if "locks" not in record:
            continue
        if (start is not None and record["wall"] < start) or (end is not None and record["wall"] >= end):
            continue
        samples += 1
        for lock in record["locks"]:
            key = (str(lock["rel"]), lock["type"])
            locks[key].append(lock["locks"])
            xacts[key].append(lock["xacts"])
            if "most_shared" in lock:
                shared[key].append(lock["most_shared"])
    return [
        {
            "relation": rel,
            "type": kind,
            "samples": len(locks[(rel, kind)]),
            "of": samples,
            "locks_mean": round(statistics.mean(locks[(rel, kind)]), 1),
            "locks_max": max(locks[(rel, kind)]),
            "holders_mean": round(statistics.mean(xacts[(rel, kind)]), 1),
            "holders_max": max(xacts[(rel, kind)]),
            **({"one_object_holders_max": max(shared[(rel, kind)])} if shared[(rel, kind)] else {}),
        }
        for rel, kind in sorted(locks)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    sub = parser.add_subparsers(dest="command", required=True)
    sampling = sub.add_parser("sample", help="sample until SIGTERM or Ctrl-C")
    sampling.add_argument("--output", type=Path, required=True)
    sampling.add_argument("--interval", type=float, default=1.0)
    summary = sub.add_parser("summarize", help="per relation and granularity, one JSON line each")
    summary.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.command == "sample":
        sample(args.output, args.interval)
    else:
        for row in summarize(args.path):
            print(json.dumps(row))


if __name__ == "__main__":
    main()
