"""The Dory TPC-C agent in the contention experiment of the earlier AoD report
(branch hack-result: tau-bench/src/premise_bench/aod/experiment.py and
aod-results/postgres-onepair-10s-20261002T135345Z/comparison.md): one
foreground and 16 background workflows, released together, all on Dory, and
the report's metrics per task type.

    TPCC_DATABASE_URL=postgresql+psycopg://...   business database (reloaded)
    DORY_SYSTEM_DATABASE_URL=postgresql+psycopg://...
    PYTHONPATH=../../dory-dbos:../../dory-core python contention.py

    foreground  agent: mini_dory_agent's supply_chain_workflow, unchanged, for
                customer 2 of (W1, D1); five scripted model calls.
    background  neworder-0, 2, ...: two reasoning stages, then a NewOrder on
                (W1, D1), the agent's district: the agent and these take their
                order IDs from the same d_next_o_id.
                stock-1, 3, ...: two reasoning stages, then a NewOrder on
                (W2, D1) or (W3, D1) that orders one of the two items whose
                stock the agent checks there.
                The reasoning stages read facts no NewOrder changes (an item's
                name and price, a customer's credit), so their inputs stay the
                same; each is a compute step that takes reasoning_delay.

The reference's settings: 10 s per model call and per reasoning stage, seed
0, arrival jitter 0-0.05 s, every workflow waiting at one barrier, at most 8
attempts and a deadline of 1800 s (these replace mini_dory_agent's own
before launch).

Per task type, as the reference reports: submitted, committed and given-up
workflows; end-to-end time (start to commit or giveup); goodput, committed
workflows per second of the whole experiment's window (until the last
workflow finished) and of the type's own; validations (V) and how they
ended; time spent in V that rolled back; and the model or reasoning calls
actually made. After the run, with every workflow finished, the database is
checked: TPC-C consistency conditions 2-4 and the stock counters
(checks.py), the agent's order against its result, and the orders on each
district since the load against the workflows that committed.

The results go to --out (results/contention-<UTC time> by default): run.json
(settings, one record per workflow, checks), task_type_metrics.csv (the
reference's columns), summary.md and events.log.
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import contextlib
import csv
import json
import logging
import os
import random
import re
import statistics
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psycopg
import sqlalchemy as sa

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

from dory import FakeLLMServer  # noqa: E402

import checks  # noqa: E402
import scripted_model  # noqa: E402
import tpcc_schema  # noqa: E402
from run_repro import commit_label  # noqa: E402

AGENT = "agent"  # workflow IDs end in "-<run ID>"
TYPES = ("Agent", "NewOrder on (W1, D1)", "Stock in W2/W3")
_EVENT = re.compile(r"^a(\d+) (PREPARE|VALIDATE|REPAIR) (.*)$")
_CONFLICT = re.compile(r"^a\d+ VALIDATE (\w+): validate again in ")


def task_type(workflow_id: str) -> str:
    if workflow_id.startswith(AGENT):
        return TYPES[0]
    return TYPES[1] if workflow_id.startswith("neworder-") else TYPES[2]


class Events(logging.Handler):
    """Dory's DEBUG events by workflow ID, with their times; also written to a
    file. Handler.handle holds the handler's lock around emit."""

    def __init__(self, out) -> None:
        super().__init__(logging.DEBUG)
        self.out = out
        self.by_workflow: dict[str, list[tuple[float, str]]] = collections.defaultdict(list)

    def emit(self, record: logging.LogRecord) -> None:
        text = record.getMessage()
        print(text, file=self.out, flush=True)
        if text.startswith("Dory "):
            workflow_id, _, event = text[5:].partition(" ")
            self.by_workflow[workflow_id].append((record.created, event))


def dory_metrics(events: list[tuple[float, str]]) -> dict[str, Any]:
    """Validations (V), how each ended and how long it took, and repairs."""
    m: dict[str, Any] = {"validations": 0, "conflicts": 0, "deviations": 0, "repairs": 0,
                         "transactions": []}
    began = None
    for t, text in events:
        if _CONFLICT.match(text) and began is not None:
            m["conflicts"] += 1
            m["transactions"].append({"seconds": t - began, "outcome": "conflict"})
            began = None
        elif text.startswith("committed ") and began is not None:
            m["transactions"].append({"seconds": t - began, "outcome": "commit"})
            began = None
        elif (e := _EVENT.match(text)) is not None:
            phase, action = e.group(2), e.group(3)
            if phase == "VALIDATE" and action == "begin V":
                m["validations"] += 1
                began = t
            elif phase == "VALIDATE" and action.endswith("roll back V") and began is not None:
                m["deviations"] += 1
                m["transactions"].append({"seconds": t - began, "outcome": "deviation"})
                began = None
            elif phase == "REPAIR" and action.startswith("run the function"):
                m["repairs"] += 1
    return m


def plan(seed: int, workers: int, agent_items: list[int], run_id: str) -> list[dict[str, Any]]:
    """What each background workflow orders: even workers on (W1, D1), odd
    ones on W2 or W3 with one of the two items the agent checks there."""
    checked = list(dict.fromkeys(agent_items))[:2]
    others = [i for i in range(1, tpcc_schema.ITEMS + 1) if i not in agent_items]
    jobs = []
    for i in range(workers):
        rng = random.Random(seed * 1000 + i)
        if i % 2 == 0:
            w, items = 1, rng.sample(others, 5)
            customers = [c for c in range(1, tpcc_schema.CUSTOMERS + 1) if c != 2]
            job = {"workflow_id": f"neworder-{i}-{run_id}", "warehouse_id": w,
                   "customer_id": customers[(i // 2) % len(customers)]}
        else:
            w = 2 + (i // 2) % 2
            items = [checked[(i // 4) % len(checked)]] + rng.sample(others, 4)
            job = {"workflow_id": f"stock-{i}-{run_id}", "warehouse_id": w,
                   "customer_id": 1 + (i // 2) % tpcc_schema.CUSTOMERS}
        job["items"] = [{"item_id": item, "supply_warehouse_id": w, "quantity": rng.randint(1, 10)}
                        for item in items]
        jobs.append(job)
    return jobs


def define_background(reasoning_calls: collections.Counter):
    """The background workflow, on the agent's datasource."""
    from dbos import DBOS
    from sqlalchemy import text

    from mini_dory_tools import ds, new_order_step

    @ds.transaction()
    def read_item(item_id: int) -> dict:
        row = ds.sql_session().execute(
            text("SELECT i_name, i_price FROM item WHERE i_id = :i"), {"i": item_id}
        ).one()
        return {"item_id": item_id, "name": row[0], "price": str(row[1])}

    @ds.transaction()
    def read_customer(warehouse_id: int, customer_id: int) -> dict:
        row = ds.sql_session().execute(
            text("SELECT c_last, c_credit FROM customer WHERE c_w_id = :w AND c_d_id = 1 AND c_id = :c"),
            {"w": warehouse_id, "c": customer_id},
        ).one()
        return {"customer_id": customer_id, "last": row[0], "credit": row[1]}

    @DBOS.step(dory=True)
    def reason(workflow_id: str, stage: str, delay: float, facts: dict) -> dict:
        reasoning_calls[workflow_id] += 1
        time.sleep(delay)
        return {"stage": stage, "facts": facts, "decision": "order"}

    @DBOS.workflow(dory=True)
    def background(workflow_id: str, warehouse_id: int, customer_id: int, items: list[dict],
                   delay: float) -> dict:
        reason(workflow_id, "item", delay, read_item(items[0]["item_id"]))
        reason(workflow_id, "customer", delay, read_customer(warehouse_id, customer_id))
        order = new_order_step(warehouse_id, 1, customer_id, items)
        return {"order_id": order["order_id"], "warehouse_id": warehouse_id}

    return background


def release(args, agent_id, agent_workflow, background, jobs, request, set_id) -> list[dict[str, Any]]:
    """Every workflow waits at one barrier, then starts after its seeded
    arrival jitter, as the reference releases them."""
    ids = [j["workflow_id"] for j in jobs] + [agent_id]
    barrier = threading.Barrier(len(ids) + 1)
    arrivals = [random.Random(args.seed * 1000 + i).uniform(0, args.arrival_jitter)
                for i in range(len(ids))]
    released = [0.0]

    def worker(index: int) -> dict[str, Any]:
        workflow_id = ids[index]
        barrier.wait()
        time.sleep(arrivals[index])
        start = time.monotonic()
        outcome, error, output = "committed", None, None
        try:
            with set_id(workflow_id):
                if workflow_id == agent_id:
                    output = asyncio.run(agent_workflow(request, 1, 1, 2))
                else:
                    job = jobs[index]
                    output = background(workflow_id, job["warehouse_id"], job["customer_id"],
                                        job["items"], args.reasoning_delay)
        except Exception as exc:  # a giveup: the outcome is in the events too
            outcome, error = "giveup", f"{type(exc).__name__}: {exc}"
        finished = time.monotonic()
        return {"workflow_id": workflow_id, "task_type": task_type(workflow_id),
                "arrival_seconds": arrivals[index], "elapsed_seconds": finished - start,
                "finished_at_seconds": finished - released[0], "outcome": outcome,
                "error": error, "output": output}

    with ThreadPoolExecutor(max_workers=len(ids)) as pool:
        futures = [pool.submit(worker, i) for i in range(len(ids))]
        released[0] = time.monotonic()
        barrier.wait()
        return [f.result() for f in futures]


def check(url: str, records: list[dict[str, Any]]) -> dict[str, Any]:
    """The checks of the database once every workflow finished."""
    agent = next(r for r in records if r["task_type"] == TYPES[0])
    expected: dict[int, set[int]] = collections.defaultdict(set)
    for r in records:
        if r["outcome"] == "committed" and r["output"] and r["output"].get("order_id") is not None:
            expected[r["output"].get("warehouse_id", 1)].add(r["output"]["order_id"])
    with psycopg.connect(tpcc_schema.psycopg_url(url)) as conn:
        problems = checks.consistency(conn)
        problems += checks.agent_order(conn, 1, 1, 2, agent["output"] if agent["outcome"] == "committed" else None)
        for w in range(1, tpcc_schema.WAREHOUSES + 1):
            placed = {o for (o,) in conn.execute(
                "SELECT o_id FROM orders WHERE o_w_id = %s AND o_d_id = 1 AND o_id > %s",
                (w, tpcc_schema.CUSTOMERS))}
            if placed != expected[w]:
                problems.append(f"(W{w}, D1) has new orders {sorted(placed)}, the committed "
                                f"workflows reported {sorted(expected[w])}")
    return {"problems": problems, "passed": not problems}


def type_metrics(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The reference's task_type_metrics.csv columns, and the tables' extras."""
    window = max(r["finished_at_seconds"] for r in records)
    rows = []
    for kind in TYPES:
        rs = [r for r in records if r["task_type"] == kind]
        if not rs:  # no background workflows
            continue
        e2e = [r["elapsed_seconds"] for r in rs]
        committed = sum(r["outcome"] == "committed" for r in rs)
        type_window = max(r["finished_at_seconds"] for r in rs)
        validations = sum(r["validations"] for r in rs)
        rows.append({
            "method": "dory", "task_type": kind, "submitted": len(rs), "committed": committed,
            "giveups": len(rs) - committed, "e2e_seconds_mean": statistics.mean(e2e),
            "e2e_seconds_min": min(e2e), "e2e_seconds_max": max(e2e),
            "whole_experiment_window_seconds": window,
            "whole_experiment_goodput_tasks_per_second": committed / window,
            "aborted_transaction_seconds_mean": statistics.mean(r["aborted_seconds"] for r in rs),
            "new_model_calls_mean": statistics.mean(r["model_calls"] for r in rs),
            "type_window_seconds": type_window, "type_goodput_tasks_per_second": committed / type_window,
            "validations": validations, "conflicts": sum(r["conflicts"] for r in rs),
            "deviations": sum(r["deviations"] for r in rs),
            "repairs": sum(r["repairs"] for r in rs),
        })
    return rows


def rate(part: int, whole: int) -> str:
    return f"{part}/{whole} ({100 * part / whole:.2f}%)" if whole else "0/0"


def write_summary(path: Path, config: dict[str, Any], rows: list[dict[str, Any]],
                  records: list[dict[str, Any]], checked: dict[str, Any]) -> None:
    out = [
        "# TPC-C agent on Dory: contention experiment",
        "",
        f"Started {config['started']}, commit {config['commit']}. PostgreSQL, SERIALIZABLE; "
        f"scripted model, {config['scripted_delay']:g} s per call; {config['workers']} background "
        f"workflows plus the agent; reasoning {config['reasoning_delay']:g} s per stage; seed "
        f"{config['seed']}; arrival jitter 0-{config['arrival_jitter']:g} s; at most "
        f"{config['max_attempts']} attempts; deadline {config['deadline']:g} s. Settings and "
        "metrics follow branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z.",
        "",
        "| Task type | Submitted | Committed | Giveups | E2E mean / min / max (s) | "
        "Whole-experiment goodput (tasks/s) | Type-batch goodput (tasks/s) |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        out.append(
            f"| {r['task_type']} | {r['submitted']} | {r['committed']} | {r['giveups']} | "
            f"{r['e2e_seconds_mean']:.3f} / {r['e2e_seconds_min']:.3f} / {r['e2e_seconds_max']:.3f} | "
            f"{r['whole_experiment_goodput_tasks_per_second']:.6f} (window "
            f"{r['whole_experiment_window_seconds']:.3f} s) | {r['type_goodput_tasks_per_second']:.6f} "
            f"(window {r['type_window_seconds']:.3f} s) |")
    out += ["", "| Task type | Validations total / per task | Conflict aborts | All V aborts | "
            "Repairs | Aborted V time per task (s) | New model calls per task |",
            "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        aborts = r["conflicts"] + r["deviations"]
        out.append(
            f"| {r['task_type']} | {r['validations']} / {r['validations'] / r['submitted']:.3f} | "
            f"{rate(r['conflicts'], r['validations'])} | {rate(aborts, r['validations'])} | "
            f"{r['repairs']} | {r['aborted_transaction_seconds_mean']:.6f} | "
            f"{r['new_model_calls_mean']:.3f} |")
    out += ["", "| Workflow | Outcome | E2E (s) | Validations | Conflicts | Deviations | Repairs | "
            "Model calls |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in records:
        out.append(f"| {r['workflow_id']} | {r['outcome']} | {r['elapsed_seconds']:.3f} | "
                   f"{r['validations']} | {r['conflicts']} | {r['deviations']} | {r['repairs']} | "
                   f"{r['model_calls']} |")
    out += ["", "Checks: " + ("all passed (TPC-C conditions 2-4, stock counters, the agent's order, "
                              "the orders on each district against the committed workflows)."
                              if checked["passed"] else "FAILED")]
    out += [f"- {p}" for p in checked["problems"]]
    path.write_text("\n".join(out) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workers", type=int, default=16, help="background workflows")
    parser.add_argument("--scripted-delay", type=float, default=10.0, help="seconds per model call")
    parser.add_argument("--reasoning-delay", type=float, default=10.0, help="seconds per reasoning stage")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--arrival-jitter", type=float, default=0.05)
    parser.add_argument("--max-attempts", type=int, default=8)
    parser.add_argument("--deadline", type=float, default=1800.0)
    parser.add_argument("--pool-size", type=int,
                        help="Dory's business connection pool (default: one per workflow, at least 20)")
    parser.add_argument("--out", help="results directory (default: results/contention-<UTC time>)")
    args = parser.parse_args()
    if args.pool_size is None:
        args.pool_size = max(20, args.workers + 2)

    started = datetime.now(timezone.utc)
    out = Path(args.out) if args.out else HERE / "results" / f"contention-{started:%Y%m%dT%H%M%SZ}"
    out.mkdir(parents=True, exist_ok=True)
    url = os.environ["TPCC_DATABASE_URL"]
    tpcc_schema.load(url)
    run_id = uuid.uuid4().hex[:8]
    agent_id = f"{AGENT}-{run_id}"
    # A DBOS system database of the run's own, dropped afterwards: DBOS would
    # otherwise recover the unfinished workflows of an interrupted run.
    shared_sys = sa.engine.make_url(os.environ["DORY_SYSTEM_DATABASE_URL"])
    run_sys = shared_sys.set(database=f"{shared_sys.database}_{run_id}")
    os.environ["DORY_SYSTEM_DATABASE_URL"] = run_sys.render_as_string(hide_password=False)
    jobs = plan(args.seed, args.workers, tpcc_schema.latest_order_items(url, 1, 1, 2), run_id)
    reasoning_calls: collections.Counter = collections.Counter()

    with open(out / "events.log", "a") as log, FakeLLMServer(
        scripted_model.respond, latency_seconds=(args.scripted_delay, args.scripted_delay)
    ) as server:
        os.environ["OPENAI_BASE_URL"] = server.base_url
        os.environ["OPENROUTER_API_KEY"] = "scripted"
        os.environ["OPENAI_MODEL"] = "scripted-tpcc"
        # Dory decides at launch whether it logs its events.
        dory_logger = logging.getLogger("dory")
        dory_logger.setLevel(logging.DEBUG)
        with contextlib.redirect_stdout(log):
            import mini_dory_agent
            from dbos import DBOS, SetWorkflowID
            from dbos import _dbos

            background = define_background(reasoning_calls)
            # The reference's limits replace the agent's own (3 attempts, 900 s),
            # and the business pool has a connection for every workflow: a
            # validation waiting for a row lock holds its connection.
            _dbos._dbos_global_instance._dory_settings.update(
                max_attempts=args.max_attempts, deadline_seconds=args.deadline,
                engine_kwargs={"pool_size": args.pool_size})
            DBOS.launch()
        for handler in list(dory_logger.handlers):
            dory_logger.removeHandler(handler)
        events = Events(log)
        dory_logger.addHandler(events)
        dory_logger.propagate = False

        config = {"started": started.strftime("%Y-%m-%d %H:%M:%S UTC"), "commit": commit_label(),
                  "run_id": run_id, **vars(args)}
        config.pop("out")
        print(f"{args.workers} background workflows plus the agent; results in {out}", flush=True)
        try:
            with contextlib.redirect_stdout(log):
                results = release(args, agent_id, mini_dory_agent.supply_chain_workflow, background, jobs,
                                  mini_dory_agent.REQUEST, SetWorkflowID)
        finally:
            DBOS.destroy()
            drop_database(shared_sys, run_sys.database)
        agent_calls = len(server.requests)

    records = []
    for r in results:
        m = dory_metrics(events.by_workflow.get(r["workflow_id"], []))
        records.append({
            **r, **m,
            "aborted_seconds": sum(t["seconds"] for t in m["transactions"] if t["outcome"] != "commit"),
            "model_calls": agent_calls if r["workflow_id"] == agent_id else reasoning_calls[r["workflow_id"]],
        })
    checked = check(url, records)
    rows = type_metrics(records)
    (out / "run.json").write_text(json.dumps(
        {"config": config, "jobs": jobs, "records": records, "checks": checked},
        indent=2, default=str) + "\n")
    with open(out / "task_type_metrics.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    write_summary(out / "summary.md", config, rows, records, checked)
    for r in rows:
        print(f"{r['task_type']:22} committed {r['committed']}/{r['submitted']}  "
              f"E2E mean {r['e2e_seconds_mean']:.1f} s (max {r['e2e_seconds_max']:.1f})  "
              f"goodput {r['whole_experiment_goodput_tasks_per_second']:.4f}/s  "
              f"model calls {r['new_model_calls_mean']:.2f}", flush=True)
    print("checks passed" if checked["passed"] else f"checks FAILED: {checked['problems']}", flush=True)
    sys.exit(0 if checked["passed"] and all(r["outcome"] == "committed" for r in records) else 1)


def drop_database(url: sa.engine.URL, name: str) -> None:
    engine = sa.create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
