"""Run the Dory TPC-C agent under concurrent NewOrder traffic and count what
Dory did.

    TPCC_DATABASE_URL=postgresql+psycopg://...   business database (reloaded each run)
    DORY_SYSTEM_DATABASE_URL=postgresql+psycopg://...
    PYTHONPATH=../../dory-dbos:../../dory-core python run_repro.py --rate 0.5 --runs 3

Each run reloads the small TPC-C database (tpcc_schema.py), starts the
NewOrder writer on (W1, D1) at --rate transactions per second
(neworder_writer.py), and runs mini_dory_agent's supply_chain_workflow
unchanged against the scripted model (scripted_model.py). With
--stock-rate, writers on (W2, D1) and (W3, D1) also commit NewOrders that
each order one of the two items whose stock the scripted model checks in W2
and W3, so the stock rows it reads change too. The table counts, per run,
Dory's attempts, validates, repairs and the steps that deviated (from its
DEBUG events), the model calls, the writers' commits, the time and the
outcome. Dory's events and the agent's output go to --log.
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import contextlib
import logging
import os
import re
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

from dory import FakeLLMServer  # noqa: E402

import scripted_model  # noqa: E402
import tpcc_schema  # noqa: E402
from neworder_writer import NewOrderWriter  # noqa: E402

EVENT = re.compile(r"^Dory (\S+) (.*)$")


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
        "attempts": max(attempts, default=0),
        "validates": sum(1 for e in events if e.endswith("VALIDATE begin V")),
        "repairs": sum(1 for e in events if re.match(r"a\d+ REPAIR run the function", e)),
        "deviated": dict(deviated),
        # db steps that ended with an error (a duplicate order ID, ...)
        "db_errors": sum(1 for e in events if re.search(r"run outside V \d+:\w+: error", e)),
        # conflicts (40001, 40P01) of db steps run outside V
        "conflicts": sum(1 for e in events if "outside V, try again" in e),
        "outcome": outcome,
    }


async def run_all(args, workflow, request, set_id, server, events, log) -> list[dict]:
    rows = []
    url = os.environ["TPCC_DATABASE_URL"]
    for n in range(1, args.runs + 1):
        tpcc_schema.load(url)
        items = tpcc_schema.latest_order_items(url, 1, 1, 2)
        avoid = frozenset(items)
        writer = NewOrderWriter(url, args.rate, avoid_items=avoid, seed=args.seed + n).start()
        # The scripted model checks the first two items in W2 and W3.
        checked = tuple(dict.fromkeys(items))[:2]
        stock_writers = [
            NewOrderWriter(url, args.stock_rate / 2, w=w, avoid_items=avoid,
                           include_items=checked, seed=args.seed + 10 * n + w).start()
            for w in (2, 3)
        ]
        calls_before = len(server.requests)
        workflow_id = f"repro-{n}-{uuid.uuid4().hex[:8]}"
        error = result = None
        started = time.perf_counter()
        try:
            with set_id(workflow_id), contextlib.redirect_stdout(log):
                result = await workflow(request, 1, 1, 2)
        except Exception as exc:  # the outcome is in the events too
            error = f"{type(exc).__name__}: {exc}"
        seconds = time.perf_counter() - started
        for w in (writer, *stock_writers):
            w.stop()
        row = summarize(events.by_workflow.get(workflow_id, []))
        row.update(
            run=n,
            model_calls=len(server.requests) - calls_before,
            writer_commits=writer.committed,
            stock_writer_commits=sum(w.committed for w in stock_writers),
            seconds=round(seconds, 1),
            order_id=(result or {}).get("order_id"),
            error=error,
        )
        rows.append(row)
        print(
            f"run {n}: {row['outcome'][:70]:70} attempts={row['attempts']} "
            f"validates={row['validates']} repairs={row['repairs']} "
            f"model_calls={row['model_calls']} writer={row['writer_commits']} "
            f"stock_writer={row['stock_writer_commits']} "
            f"db_errors={row['db_errors']} conflicts={row['conflicts']} "
            f"{row['seconds']}s order_id={row['order_id']} deviated={row['deviated']}",
            flush=True,
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rate", type=float, default=0.5,
                        help="NewOrder transactions per second on (W1, D1); 0 turns the writer off")
    parser.add_argument("--stock-rate", type=float, default=0.0,
                        help="NewOrder transactions per second on (W2, D1) and (W3, D1), each "
                             "ordering an item whose stock the scripted model checks there")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--latency", type=float, nargs=2, default=(3.0, 5.0),
                        metavar=("LOW", "HIGH"), help="model latency range in seconds")
    parser.add_argument("--seed", type=int, default=100)
    parser.add_argument("--log", default=str(HERE / "repro.log"))
    args = parser.parse_args()

    with open(args.log, "a") as log, FakeLLMServer(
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

        print(f"rate={args.rate}/s on (W1, D1), stock rate={args.stock_rate}/s on W2 and W3, "
              f"model latency {args.latency[0]}-{args.latency[1]}s, {args.runs} runs; "
              f"events in {args.log}", flush=True)
        try:
            asyncio.run(
                run_all(args, mini_dory_agent.supply_chain_workflow, mini_dory_agent.REQUEST, SetWorkflowID,
                        server, events, log)
            )
        finally:
            DBOS.destroy()


if __name__ == "__main__":
    main()
