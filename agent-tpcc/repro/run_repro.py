"""Run the Dory TPC-C agent under concurrent NewOrder traffic, check the
database after each run, and write the results.

    TPCC_DATABASE_URL=postgresql+psycopg://...   business database (reloaded each run)
    DORY_SYSTEM_DATABASE_URL=postgresql+psycopg://...
    PYTHONPATH=../../dory-dbos:../../dory-core python run_repro.py --rate 0.5 --runs 3
    PYTHONPATH=... python run_repro.py --rate 0 0.5 2 --stock-rate 0 0.2 0.5 --runs 5

--rate and --stock-rate take one or more values; every pair of them is a
cell, and each cell runs --runs times. Each run reloads the small TPC-C
database (tpcc_schema.py), starts the NewOrder writer on (W1, D1) at --rate
transactions per second (neworder_writer.py), and runs mini_dory_agent's
supply_chain_workflow unchanged against the scripted model
(scripted_model.py). With --stock-rate, writers on (W2, D1) and (W3, D1)
also commit NewOrders that each order one of the two items whose stock the
scripted model checks in W2 and W3, so the stock rows it reads change too.
Run n of every cell gives the writers the same seeds.

After each run, with the writers stopped, checks.py checks the database: the
TPC-C consistency conditions, the stock counters, the agent's order against
the workflow's result, and Dory's workflow status. A run passes when the
workflow committed and the checks found no problem.

The results go to --out (results/<UTC time> by default): runs.jsonl, a line
per run with Dory's attempts, validates, repairs, the steps that deviated
and the conflicts (from its DEBUG events), the model calls, the writers'
commits, the time, the outcome and the problems; summary.md, a table per
cell and the runs that did not pass; config.json, the settings; and
events.log, Dory's events and the agent's output. The exit status is 1 when
a run did not pass.
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import contextlib
import json
import logging
import os
import re
import statistics
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

from dory import FakeLLMServer  # noqa: E402

import checks  # noqa: E402
import scripted_model  # noqa: E402
import tpcc_schema  # noqa: E402
from neworder_writer import NewOrderWriter  # noqa: E402

EVENT = re.compile(r"^Dory (\S+) (.*)$")
W, D, C = 1, 1, 2  # the agent's warehouse, district and customer


class Events(logging.Handler):
    """Keeps Dory's DEBUG events per workflow ID and writes them to a file."""

    def __init__(self, out) -> None:
        super().__init__(logging.DEBUG)
        self.out = out
        self.by_workflow: dict[str, list[str]] = collections.defaultdict(list)

    def emit(self, record: logging.LogRecord) -> None:
        text = record.getMessage()
        print(text, file=self.out, flush=True)
        m = EVENT.match(text)
        if m:
            self.by_workflow[m.group(1)].append(m.group(2))


def summarize(events: list[str]) -> dict:
    attempts = {int(m.group(1)) for e in events if (m := re.match(r"a(\d+) ", e))}
    deviated = collections.Counter(
        m.group(1)
        for e in events
        if (m := re.match(r"a\d+ REPAIR affected \d+:(\w+): it deviated", e))
    )
    outcome = next(
        (e for e in reversed(events) if e.startswith(("committed ", "fails: "))), "?"
    )
    return {
        "outcome": outcome,
        "attempts": max(attempts, default=0),
        "validates": sum(1 for e in events if e.endswith("VALIDATE begin V")),
        # validates that ended with a conflict (40001, 40P01) in V
        "v_conflicts": sum(1 for e in events if re.search(r"VALIDATE \w+: validate again", e)),
        "repairs": sum(1 for e in events if re.match(r"a\d+ REPAIR run the function", e)),
        "deviated": dict(deviated),
        # db steps that ended with an error (a duplicate order ID, ...)
        "db_errors": sum(1 for e in events if re.search(r"run outside V \d+:\w+: error", e)),
        # conflicts (40001, 40P01) of db steps run outside V
        "outside_v_conflicts": sum(1 for e in events if "outside V, try again" in e),
    }


async def run_one(args, rate, stock_rate, n, workflow, request, set_id, server, events, log) -> dict:
    url = os.environ["TPCC_DATABASE_URL"]
    tpcc_schema.load(url)
    items = tpcc_schema.latest_order_items(url, W, D, C)
    avoid = frozenset(items)
    writer = NewOrderWriter(url, rate, avoid_items=avoid, seed=args.seed + n).start()
    # The scripted model checks the first two items in W2 and W3.
    agent_checks = tuple(dict.fromkeys(items))[:2]
    stock_writers = [
        NewOrderWriter(url, stock_rate / 2, w=w, avoid_items=avoid,
                       include_items=agent_checks, seed=args.seed + 10 * n + w).start()
        for w in (2, 3)
    ]
    calls_before = len(server.requests)
    workflow_id = f"repro-r{rate:g}-s{stock_rate:g}-{n}-{uuid.uuid4().hex[:8]}"
    error = result = None
    started = time.perf_counter()
    try:
        with set_id(workflow_id), contextlib.redirect_stdout(log):
            result = await workflow(request, W, D, C)
    except Exception as exc:  # the outcome is in the events too
        error = f"{type(exc).__name__}: {exc}"
    seconds = time.perf_counter() - started
    for w in (writer, *stock_writers):
        w.stop()
    checked = checks.check_run(url, W, D, C, workflow_id, result)
    row = {"rate": rate, "stock_rate": stock_rate, "run": n, "workflow_id": workflow_id}
    row.update(summarize(events.by_workflow.get(workflow_id, [])))
    row.update(
        model_calls=len(server.requests) - calls_before,
        writer_commits=writer.committed,
        writer_failures=writer.failed,
        stock_writer_commits=sum(w.committed for w in stock_writers),
        stock_writer_failures=sum(w.failed for w in stock_writers),
        seconds=round(seconds, 1),
        order_id=(result or {}).get("order_id"),
        error=error,
        dory_status=checked["dory_status"],
        problems=checked["problems"],
    )
    row["passed"] = result is not None and not row["problems"]
    return row


def _spread(values: list[float]) -> str:
    """median (min-max)"""
    if not values:
        return "-"
    fmt = "{:g}" if all(float(v).is_integer() for v in values) else "{:.1f}"
    med, low, high = (fmt.format(v) for v in (statistics.median(values), min(values), max(values)))
    return med if low == high else f"{med} ({low}-{high})"


def write_summary(path: Path, config: dict, rows: list[dict]) -> None:
    cells: dict[tuple[float, float], list[dict]] = collections.defaultdict(list)
    for row in rows:
        cells[(row["rate"], row["stock_rate"])].append(row)
    out = [
        "# Dory TPC-C agent: test results",
        "",
        f"- Started {config['started']}, commit {config['commit']}",
        f"- Runs per cell: {config['runs']}; scripted model, latency "
        f"{config['latency'][0]:g}-{config['latency'][1]:g} s; writers' seed {config['seed']}",
        "- W1: NewOrder/s on (W1, D1), the agent's district. W2+W3: NewOrder/s on (W2, D1) and "
        "(W3, D1), each ordering an item whose stock the agent checks there.",
        "- Each column: median (min-max) over the cell's runs. Passed: the workflow committed and "
        "the checks of the database found no problem.",
        "",
        "| W1 | W2+W3 | passed | model calls | repairs | validates | V conflicts | seconds "
        "| W1 commits | W2+W3 commits |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    columns = ("model_calls", "repairs", "validates", "v_conflicts", "seconds",
               "writer_commits", "stock_writer_commits")
    for (rate, stock_rate), runs in sorted(cells.items()):
        spreads = " | ".join(_spread([r[key] for r in runs]) for key in columns)
        out.append(f"| {rate:g} | {stock_rate:g} | {sum(r['passed'] for r in runs)}/{len(runs)} "
                   f"| {spreads} |")
    failed = [r for r in rows if not r["passed"]]
    out += ["", "## Runs that did not pass", ""]
    if not failed:
        out.append("None.")
    for r in failed:
        out.append(f"- `{r['workflow_id']}` (W1 {r['rate']:g}, W2+W3 {r['stock_rate']:g}, "
                   f"run {r['run']}): {r['outcome']}")
        out += [f"  - {p}" for p in r["problems"]]
    path.write_text("\n".join(out) + "\n")


def commit_label() -> str:
    """The checked-out commit, and whether tracked files changed since."""
    try:
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=HERE,
                              capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=HERE,
                               capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return head + (" with uncommitted changes" if dirty else "")


async def run_all(args, out: Path, workflow, request, set_id, server, events, log) -> list[dict]:
    rows = []
    with open(out / "runs.jsonl", "w") as runs:
        for rate in args.rate:
            for stock_rate in args.stock_rate:
                for n in range(1, args.runs + 1):
                    row = await run_one(args, rate, stock_rate, n, workflow, request, set_id,
                                        server, events, log)
                    rows.append(row)
                    print(json.dumps(row), file=runs, flush=True)
                    print(
                        f"W1 {rate:g} W2+W3 {stock_rate:g} run {n}: "
                        f"{'PASS' if row['passed'] else 'FAIL'} {row['outcome'][:60]:60} "
                        f"validates={row['validates']} repairs={row['repairs']} "
                        f"model_calls={row['model_calls']} {row['seconds']}s "
                        f"order_id={row['order_id']} deviated={row['deviated']}",
                        flush=True,
                    )
                    for problem in row["problems"]:
                        print(f"    {problem}", flush=True)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rate", type=float, nargs="+", default=[0.5],
                        help="NewOrder transactions per second on (W1, D1); 0 turns the writer off")
    parser.add_argument("--stock-rate", type=float, nargs="+", default=[0.0],
                        help="NewOrder transactions per second on (W2, D1) and (W3, D1), each "
                             "ordering an item whose stock the scripted model checks there")
    parser.add_argument("--runs", type=int, default=3, help="runs per cell")
    parser.add_argument("--latency", type=float, nargs=2, default=(3.0, 5.0),
                        metavar=("LOW", "HIGH"), help="model latency range in seconds")
    parser.add_argument("--seed", type=int, default=100)
    parser.add_argument("--out", help="results directory (default: results/<UTC time>)")
    args = parser.parse_args()

    started = datetime.now(timezone.utc)
    out = Path(args.out) if args.out else HERE / "results" / started.strftime("%Y%m%dT%H%M%SZ")
    out.mkdir(parents=True, exist_ok=True)

    with open(out / "events.log", "a") as log, FakeLLMServer(
        scripted_model.respond, latency_seconds=tuple(args.latency), seed=args.seed
    ) as server:
        os.environ["OPENAI_BASE_URL"] = server.base_url
        os.environ["OPENROUTER_API_KEY"] = "scripted"
        os.environ["OPENAI_MODEL"] = "scripted-tpcc"

        dory_logger = logging.getLogger("dory")
        dory_logger.setLevel(logging.DEBUG)
        events = Events(log)

        with contextlib.redirect_stdout(log):
            import mini_dory_agent
            from dbos import DBOS, SetWorkflowID

            DBOS.launch()
        # Keep Dory's events out of the console: only this handler gets them.
        for handler in list(dory_logger.handlers):
            dory_logger.removeHandler(handler)
        dory_logger.addHandler(events)
        dory_logger.propagate = False

        config = {
            "started": started.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "commit": commit_label(),
            "rate": args.rate,
            "stock_rate": args.stock_rate,
            "runs": args.runs,
            "latency": list(args.latency),
            "seed": args.seed,
            "agent_timeout_seconds": mini_dory_agent.AGENT_TIMEOUT,
            "workflow_deadline_seconds": mini_dory_agent.WORKFLOW_DEADLINE,
        }
        (out / "config.json").write_text(json.dumps(config, indent=2) + "\n")
        print(f"W1 rates {args.rate}, W2+W3 rates {args.stock_rate}, {args.runs} runs per cell; "
              f"results in {out}", flush=True)
        try:
            rows = asyncio.run(
                run_all(args, out, mini_dory_agent.supply_chain_workflow, mini_dory_agent.REQUEST,
                        SetWorkflowID, server, events, log)
            )
        finally:
            DBOS.destroy()

    write_summary(out / "summary.md", config, rows)
    passed = sum(r["passed"] for r in rows)
    print(f"{passed}/{len(rows)} runs passed; summary in {out / 'summary.md'}", flush=True)
    sys.exit(0 if passed == len(rows) else 1)


if __name__ == "__main__":
    main()
