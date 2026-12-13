
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import threading
import time
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from agents import Agent, OpenAIChatCompletionsModel, set_tracing_disabled
from dbos import DBOS, SetWorkflowID
from openai import AsyncOpenAI
from sqlalchemy import create_engine, text

from mini_dory_runner1 import MiniDoryRunner
from tpcc_context import TPCCContext


# ============================================================
# Benchmark configuration
# ============================================================

S = 1.2
K = 3
CONCURRENCY = 15

AGENT_TIMEOUT = 180.0
RETRY_BUDGET_SECONDS = float(
    os.environ.get("RETRY_BUDGET_SECONDS", "200")
)

WORKFLOW_DEADLINE = RETRY_BUDGET_SECONDS
MAX_TURNS = 20

WAREHOUSE_IDS = tuple(range(1, 21))
DISTRICT_IDS = tuple(range(1, 11))

ELIGIBLE_CUSTOMERS: dict[tuple[int, int], np.ndarray] = {}
ELIGIBLE_CUSTOMER_WEIGHTS: dict[tuple[int, int], np.ndarray] = {}

CUSTOMER_CACHE = (
    Path(__file__).resolve().parent
    / "eligible_customers.json"
)

TPCC_DATABASE_URL = os.environ.get(
    "TPCC_DATABASE_URL",
    "postgresql+psycopg://junhaohu@localhost:5432/tpcc",
)

SYSTEM_DATABASE_URL = os.environ.get(
    "DORY_SYSTEM_DATABASE_URL",
    "postgresql+psycopg://junhaohu@localhost:5432/dbos_system",
)


DBOS(
    config={
        "name": "tpcc-agent",
        "system_database_url": SYSTEM_DATABASE_URL,
        "sys_db_pool_size": 128,
        "dory": {
            "database_url": TPCC_DATABASE_URL,
            "tenant_id": "tpcc",
            "max_attempts": 3,
            "max_validations": 8,
            "max_step_executions": 256,
            "deadline_seconds": 200.0,
            "progress_stall_seconds": 30.0,
            "conflict_backoff_seconds": 0.05,
            "compute_retry": {
                "max_attempts": 3,
                "interval_seconds": 1.0,
            },
            "engine_kwargs": {
                "pool_size": 128,
                "max_overflow": 0,
                "pool_timeout": 30,
                "pool_pre_ping": True,
            },
            "early_validation": "repair",
        },
    }
)


from mini_dory_tools import (  # noqa: E402
    DebugHooks,
    find_alternative_warehouses,
    get_item_details,
    get_latest_order,
    get_latest_pending_order,
    get_order_lines,
    place_new_order,
)


set_tracing_disabled(True)


# ============================================================
# Agent prompt: actual purchase history only
# ============================================================


AGENT_INSTRUCTIONS = """
You are an internal supply chain operations agent
operating on a TPC-C database.

Your task is to investigate a customer's previous orders,
evaluate inventory availability, and CREATE a follow-up order.

Mandatory requirements:

1. You MUST attempt to create a new order using
   the place_new_order tool.

2. Do not stop after investigating inventory or
   generating an order proposal.

3. Inspect the customer's latest order and its order lines.

4. Retrieve item and inventory information, and select
   appropriate supply warehouses.

5. Every new order must contain 5-15 order lines,
   with quantities between 1 and 10 per line.

6. Prefer warehouses with healthier stock levels,
   but do not reject an order merely because stock is low.
   Follow standard TPC-C stock semantics.

7. Do not modify or cancel existing orders.

8. Creating a new order is mandatory.

The benchmark assigns only customers whose latest order
contains at least five distinct, valid items.

Use items from the customer's actual purchase history.
Do not invent item IDs or substitute arbitrary fallback items.
Select 5-15 distinct items from the latest order and investigate
their current inventory before placing a new order.

9. Do not finish the task after constructing a plan.
   Call place_new_order to execute the plan.

"""

# AGENT_INSTRUCTIONS = """
# You are an internal supply chain operations agent
# operating on a TPC-C database.

# Your task is to create a repeat order for an existing
# customer and then conduct a post-order inventory
# and fulfillment risk assessment.

# The workflow consists of two mandatory phases.

# PHASE 1: ORDER PLACEMENT

# 1. Retrieve the customer's latest order using
#    get_latest_order.

# 2. Retrieve its order lines using get_order_lines.

# 3. Construct a follow-up order using 5-15 distinct
#    items from the customer's actual purchase history.

# 4. Preserve the historical supplying warehouse
#    whenever possible.

# 5. Each order line must have a quantity between
#    1 and 10.

# 6. Call place_new_order immediately after constructing
#    the order. Do not investigate alternative warehouses
#    or retrieve additional item details before placing
#    the order.

# 7. Follow standard TPC-C NewOrder semantics.
#    Low inventory alone is not a reason to skip ordering.

# PHASE 2: POST-ORDER RISK ASSESSMENT

# 8. After place_new_order succeeds, you MUST continue
#    investigating the inventory situation.

# 9. Retrieve current item details for every item
#    included in the newly placed order.

# 10. For every ordered item, investigate inventory
#     levels in one or two alternative warehouses.

# 11. Valid warehouse IDs are integers from 1 to 20.
#     Do not include the customer's home warehouse
#     when calling find_alternative_warehouses.

# 12. Identify items with low inventory availability
#     and recommend alternative supplying warehouses
#     when appropriate.

# 13. Evaluate the potential fulfillment risks and
#     produce a contingency plan for the order.

# 14. Do not create another order, modify the existing
#     order, or cancel any order.

# 15. Only finish after completing both order placement
#     and the post-order inventory risk assessment.

# Use actual historical item IDs. Never invent items
# or warehouse IDs.
# """


REQUEST = """
You are an internal supply chain operations agent
for a wholesale distribution company.

Create a new follow-up order for Customer {customer_id}
(Warehouse {warehouse_id}, District {district_id}).

You MUST successfully place a new order.

First, inspect the customer's latest order and its order lines,
then investigate relevant inventory.

This customer was selected because their latest order contains
at least five distinct items with valid stock records.
Select 5-15 distinct items from their purchase history.
Use the actual historical item IDs; do not invent items or
use any preselected fallback items.

Each order line must have a quantity between 1 and 10.
Choose appropriate supplying warehouses after checking stock.
Low stock alone is not a reason to skip ordering;
follow standard TPC-C NewOrder stock semantics.

Do not finish by merely proposing an order.
You MUST call place_new_order and only report success
after the order has been created.
"""
# REQUEST = """
# You are responsible for processing a routine repeat
# purchase for Customer {customer_id}
# (Warehouse {warehouse_id}, District {district_id}).

# First, inspect the customer's latest order and its
# order lines.

# Create a follow-up order containing 5-15 distinct
# items from the customer's purchase history, using
# their historical supplying warehouses whenever
# possible.

# Place the order before conducting any additional
# inventory investigation.

# After successfully placing the order, retrieve the
# current item details and investigate alternative
# warehouse availability for every ordered item.

# Prepare a fulfillment risk assessment identifying:

# - Items with limited inventory availability.
# - Alternative supplying warehouses.
# - Potential inventory shortages.
# - Recommended contingency plans.

# You must create exactly one new order and complete
# the subsequent risk assessment before returning
# your final report.
# """


def create_client() -> AsyncOpenAI:
    if os.getenv("MOCK_LLM", "0") == "1":
        from mock_llm import create_mock_client
        return create_mock_client()

    return AsyncOpenAI(
        api_key=os.environ["OPENROUTER_API_KEY"],
        base_url=os.environ["OPENAI_BASE_URL"],
        timeout=60.0,
        max_retries=0,
    )


def create_agent(client: AsyncOpenAI) -> Agent:
    return Agent(
        name="TPC-C Supply Chain Agent",
        model=OpenAIChatCompletionsModel(
            model=os.environ["OPENAI_MODEL"],
            openai_client=client,
        ),
        instructions=AGENT_INSTRUCTIONS,
        tools=[
            get_latest_pending_order,
            get_order_lines,
            get_item_details,
            find_alternative_warehouses,
            place_new_order,
            get_latest_order,
        ],
    )


# ============================================================
# Eligible customer cache
# ============================================================

def load_eligible_customers() -> dict[tuple[int, int], np.ndarray]:

    # 1. Cache exists -> load directly
    if CUSTOMER_CACHE.exists():
        print(
            f"[CACHE] Loading {CUSTOMER_CACHE}",
            flush=True,
        )

        with CUSTOMER_CACHE.open("r", encoding="utf-8") as f:
            data = json.load(f)

        customers = {
            tuple(map(int, key.split(":"))): np.asarray(
                ids,
                dtype=np.int32,
            )
            for key, ids in data.items()
        }

    # 2. Cache missing -> query PostgreSQL
    else:
        print(
            "[CACHE] Cache missing; querying PostgreSQL...",
            flush=True,
        )

        engine = create_engine(TPCC_DATABASE_URL)

        try:
            with engine.connect() as conn:
                rows = conn.execute(
                    text("""
                        WITH latest_order AS (
                            SELECT DISTINCT ON (
                                o_w_id, o_d_id, o_c_id
                            )
                                o_w_id,
                                o_d_id,
                                o_c_id,
                                o_id
                            FROM orders
                            WHERE o_w_id BETWEEN 1 AND 20
                              AND o_d_id BETWEEN 1 AND 10
                              AND o_c_id BETWEEN 1 AND 3000
                            ORDER BY
                                o_w_id,
                                o_d_id,
                                o_c_id,
                                o_id DESC
                        )
                        SELECT
                            lo.o_w_id AS warehouse_id,
                            lo.o_d_id AS district_id,
                            lo.o_c_id AS customer_id
                        FROM latest_order lo
                        JOIN order_line ol
                          ON ol.ol_w_id = lo.o_w_id
                         AND ol.ol_d_id = lo.o_d_id
                         AND ol.ol_o_id = lo.o_id
                        JOIN stock s
                          ON s.s_w_id = lo.o_w_id
                         AND s.s_i_id = ol.ol_i_id
                        GROUP BY
                            lo.o_w_id,
                            lo.o_d_id,
                            lo.o_c_id
                        HAVING COUNT(DISTINCT ol.ol_i_id) >= 5
                    """)
                ).all()

        finally:
            engine.dispose()

        customers_by_group = defaultdict(list)

        for row in rows:
            key = (
                int(row.warehouse_id),
                int(row.district_id),
            )

            customers_by_group[key].append(
                int(row.customer_id)
            )

        customers = {
            key: np.asarray(ids, dtype=np.int32)
            for key, ids in customers_by_group.items()
        }

    # 3. Validate all warehouse/district combinations
    required_groups = [
        (w, d)
        for w in WAREHOUSE_IDS
        for d in DISTRICT_IDS
    ]

    missing_groups = [
        group
        for group in required_groups
        if len(customers.get(group, [])) == 0
    ]

    if missing_groups:
        raise RuntimeError(
            f"No eligible customers in "
            f"{len(missing_groups)} groups; "
            f"examples: {missing_groups[:10]}"
        )

    # 4. Save to JSON if newly queried
    if not CUSTOMER_CACHE.exists():
        data = {
            f"{w}:{d}": ids.tolist()
            for (w, d), ids in sorted(customers.items())
        }

        temp_file = CUSTOMER_CACHE.with_name(
            CUSTOMER_CACHE.name + f".{os.getpid()}.tmp"
        )

        with temp_file.open(
            "w",
            encoding="utf-8",
        ) as f:
            json.dump(data, f)

        os.replace(temp_file, CUSTOMER_CACHE)

        print(
            f"[CACHE] Saved {CUSTOMER_CACHE}",
            flush=True,
        )

    print(
        f"[CACHE] "
        f"{sum(len(ids) for ids in customers.values())} "
        f"eligible customer tuples across "
        f"{len(customers)} groups",
        flush=True,
    )

    return customers


# ============================================================
# Dory workflow
# ============================================================

@DBOS.workflow(dory=True)
async def supply_chain_workflow(
    request: str,
    warehouse_id: int,
    district_id: int,
    customer_id: int,
) -> dict[str, Any]:

    print(
        "[DORY WORKFLOW] Starting "
        f"warehouse={warehouse_id} "
        f"district={district_id} "
        f"customer={customer_id}",
        flush=True,
    )

    context = TPCCContext(
        conn=None,
        warehouse_id=warehouse_id,
        district_id=district_id,
        customer_id=customer_id,
    )

    client = create_client()

    try:
        agent = create_agent(client)
        runner = MiniDoryRunner(client)

        run_result = await runner.run(
            agent,
            request,
            context=context,
            hooks=DebugHooks(),
            max_turns=MAX_TURNS,
        )

        print(
            f"[DORY WORKFLOW] Finished customer={customer_id}",
            flush=True,
        )

        return {
            "status": (
                "COMMITTED"
                if context.order_created
                else "NO_ORDER"
            ),
            "order_created": context.order_created,
            "order_id": (
                context.new_order_result["order_id"]
                if context.order_created
                else None
            ),
            "new_order": context.new_order_result,
            "agent_output": str(run_result.final_output),
            "agent_turns": run_result.turns,
            "warehouse_id": warehouse_id,
            "district_id": district_id,
            "customer_id": customer_id,
        }

    finally:
        await client.close()


# ============================================================
# Run one Dory workflow
# ============================================================

async def run_one_workflow(
    thread_id: int,
    customer_id: int,
    warehouse_id: int,
    district_id: int,
) -> dict[str, Any]:

    workflow_id = (
        f"tpcc-dory-thread-{thread_id}-"
        f"customer-{customer_id}-"
        f"{uuid.uuid4()}"
    )

    request = REQUEST.format(
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        district_id=district_id,
    )

    print(
        "[WORKFLOW START] "
        f"thread={thread_id} "
        f"customer={customer_id} "
        f"warehouse={warehouse_id} "
        f"district={district_id} "
        f"workflow={workflow_id}",
        flush=True,
    )

    started_at = time.perf_counter()

    try:
        with SetWorkflowID(workflow_id):
            result = await supply_chain_workflow(
                request,
                warehouse_id,
                district_id,
                customer_id,
            )

        latency_seconds = (
            time.perf_counter() - started_at
        )

        status = (
            "SUCCESS"
            if result["order_created"]
            else "NO_ORDER"
        )

        print(
            f"[{status}] "
            f"thread={thread_id} "
            f"customer={customer_id} "
            f"latency={latency_seconds:.2f}s",
            flush=True,
        )

        return {
            "status": status,
            "thread_id": thread_id,
            "customer_id": customer_id,
            "warehouse_id": warehouse_id,
            "district_id": district_id,
            "workflow_id": workflow_id,
            "latency_seconds": latency_seconds,
            "result": result,
        }

    except Exception as exc:
        latency_seconds = (
            time.perf_counter() - started_at
        )

        print(
            f"[FAILED] "
            f"thread={thread_id} "
            f"customer={customer_id} "
            f"{type(exc).__name__}: {exc}",
            flush=True,
        )

        return {
            "status": "FAILED",
            "thread_id": thread_id,
            "customer_id": customer_id,
            "warehouse_id": warehouse_id,
            "district_id": district_id,
            "workflow_id": workflow_id,
            "latency_seconds": latency_seconds,
            "error_type": type(exc).__name__,
            "error": str(exc),
        }


# ============================================================
# Worker: Zipf sampling over eligible customer groups
# ============================================================

def thread_worker(
    thread_id: int,
    shared_results: list[dict[str, Any]],
    results_lock: threading.Lock,
    worker_loops: list[asyncio.AbstractEventLoop],
    loops_lock: threading.Lock,
) -> None:

    worker_rng = np.random.default_rng(42 + thread_id)

    groups = [
        (warehouse_id, district_id)
        for warehouse_id in WAREHOUSE_IDS
        for district_id in DISTRICT_IDS
    ]

    ranks = np.arange(
        1,
        len(groups) + 1,
        dtype=float,
    )

    group_weights = ranks ** (-S)
    group_weights /= group_weights.sum()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    with loops_lock:
        worker_loops.append(loop)

    local_results: list[dict[str, Any]] = []

    try:
        for _ in range(K):

            # Select warehouse/district
            group_index = int(
                worker_rng.choice(
                    len(groups),
                    p=group_weights,
                )
            )

            warehouse_id, district_id = groups[group_index]

            # Select a customer with real purchase history
            key = (warehouse_id, district_id)

            candidates = ELIGIBLE_CUSTOMERS[key]
            candidate_weights = ELIGIBLE_CUSTOMER_WEIGHTS[key]

            customer_id = int(
                worker_rng.choice(
                    candidates,
                    p=candidate_weights,
                )
            )

            execution = loop.run_until_complete(
                run_one_workflow(
                    thread_id=thread_id,
                    customer_id=customer_id,
                    warehouse_id=warehouse_id,
                    district_id=district_id,
                )
            )

            local_results.append(execution)

    finally:
        with results_lock:
            shared_results.extend(local_results)

        asyncio.set_event_loop(None)

        print(
            f"[THREAD FINISHED] thread={thread_id}",
            flush=True,
        )


# ============================================================
# Arguments
# ============================================================

def latency_stats(values):
    if not values:
        return {k: None for k in ("mean", "p50", "p95", "p99", "max")}
    return {
        "mean": float(np.mean(values)),
        "p50": float(np.percentile(values, 50)),
        "p95": float(np.percentile(values, 95)),
        "p99": float(np.percentile(values, 99)),
        "max": float(np.max(values)),
    }


def make_arrival_plan(count, seed):
    # Sample before timing; same seed/cache/skewness => same arrivals
    # regardless of workflow completion order or baseline speed.
    rng = np.random.default_rng(seed)
    groups = [(w, d) for w in range(1, 21) for d in range(1, 11)]
    weights = np.arange(1, len(groups) + 1, dtype=float) ** (-S)
    weights /= weights.sum()
    plan = []
    for idx in rng.choice(len(groups), size=count, p=weights):
        w, d = groups[int(idx)]
        c = int(rng.choice(ELIGIBLE_CUSTOMERS[w, d],
                           p=ELIGIBLE_CUSTOMER_WEIGHTS[w, d]))
        plan.append((w, d, c))
    return plan


# One persistent event loop per executor worker thread. Keep strong
# references until DBOS.destroy() has completed, because some DBOS versions
# attach their shared executor to the worker loop as its default executor.
_openloop_worker_local = threading.local()
_openloop_worker_loops = []
_openloop_worker_loops_lock = threading.Lock()


def execute_arrival(arrival_id, customer, scheduled, enqueued, t0):
    w, d, c = customer
    started = time.perf_counter()

    if not hasattr(_openloop_worker_local, "loop"):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        _openloop_worker_local.loop = loop
        with _openloop_worker_loops_lock:
            _openloop_worker_loops.append(loop)

    loop = _openloop_worker_local.loop
    # One top-level logical workflow at a time per worker. Do not use
    # asyncio.run() or close the loop here: DBOS may share its executor.
    result = loop.run_until_complete(run_one_workflow(
        thread_id=arrival_id, customer_id=c,
        warehouse_id=w, district_id=d,
    ))
    finished = time.perf_counter()
    result.update({
        "arrival_id": arrival_id,
        "warehouse_id": w,
        "district_id": d,
        "scheduled_s": scheduled - t0,
        "enqueued_s": enqueued - t0,
        "started_s": started - t0,
        "finished_s": finished - t0,
        "dispatch_lag_s": enqueued - scheduled,
        "queue_wait_s": started - enqueued,
        "end_to_end_latency_s": finished - scheduled,
    })
    return result


def run_open_loop(args):
    rate, duration = args.arrival_rate, args.duration
    count = math.floor(rate * duration)
    plan = make_arrival_plan(count, args.seed)
    futures = []
    results = []
    with ThreadPoolExecutor(max_workers=args.max_inflight,
                            thread_name_prefix="agent-open") as pool:
        start_epoch = time.time()
        t0 = time.perf_counter()
        deadline = t0 + duration
        print(f"[MEASUREMENT START] epoch={start_epoch:.6f} "
              f"duration={duration} rate={rate} planned={count}", flush=True)
        for i, customer in enumerate(plan):
            scheduled = t0 + i / rate
            time.sleep(max(0.0, scheduled - time.perf_counter()))
            enqueued = time.perf_counter()
            if enqueued >= deadline:
                break  # Record missed arrivals instead of injecting after cutoff.
            futures.append(pool.submit(execute_arrival, i, customer,
                                       scheduled, enqueued, t0))
        time.sleep(max(0.0, deadline - time.perf_counter()))
        print(f"[MEASUREMENT END] epoch={start_epoch + duration:.6f} "
              f"submitted={len(futures)} planned={count} "
              f"unfinished={sum(not f.done() for f in futures)}", flush=True)
        # The OLTP measurement must end at the deadline, not after this drain.
        for f in futures:
            results.append(f.result())
    elapsed = time.perf_counter() - t0

    # Reconstruct active/queued counts from recorded timestamps, including
    # workflows that were still running when the measurement ended.
    started = [r for r in results if r["started_s"] < duration]
    completed = [r for r in results if r["finished_s"] <= duration]
    success = sum(r["status"] == "SUCCESS" for r in completed)
    events = []
    for r in started:
        events.append((r["started_s"], 1))
        events.append((min(r["finished_s"], duration), -1))
    active = peak = 0
    for _, delta in sorted(events):  # completion (-1) precedes start at a tie
        active += delta
        peak = max(peak, active)
    # Separate fixed-window goodput from final cohort success after drain.
    stats = {
        "arrival_rate_target": rate,
        "measurement_duration_s": duration,
        "measurement_start_epoch": start_epoch,
        "measurement_end_epoch": start_epoch + duration,
        "seed": args.seed,
        "planned_arrivals": count,
        "submitted_arrivals": len(futures),
        "missed_arrivals": count - len(futures),
        "actual_submission_rate": len(futures) / duration,
        "started_in_window": len(started),
        "completed_in_window": len(completed),
        "successful_in_window": success,
        "failed_in_window": len(completed) - success,
        "goodput_in_window": success / duration,
        "queued_at_cutoff": len(futures) - len(started),
        "running_at_cutoff": len(started) - len(completed),
        "peak_active_in_window": peak,
        "mean_active_in_window": sum(min(r["finished_s"], duration) - r["started_s"]
                                     for r in started) / duration,
        "queue_wait_seconds": latency_stats([r["queue_wait_s"] for r in results]),
        "dispatch_lag_seconds": latency_stats([r["dispatch_lag_s"] for r in results]),
        "end_to_end_latency_seconds": latency_stats([r["end_to_end_latency_s"] for r in results]),
        "drain_seconds": max(0.0, elapsed - duration),
    }
    path = args.events_file or f"openloop_dory_{uuid.uuid4().hex[:12]}.jsonl"
    with open(path, "w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r, default=str) + "\n")
    stats["events_file"] = path
    print(f"[DRAIN END] elapsed={elapsed:.3f}s results={len(results)}", flush=True)
    return results, elapsed, stats


def parse_args() -> argparse.Namespace:
    global K, CONCURRENCY, S

    parser = argparse.ArgumentParser(
        description="Run concurrent Dory TPC-C agent workflows"
    )

    parser.add_argument(
        "--k",
        type=int,
        default=K,
        help="Number of sequential workflows per thread",
    )

    parser.add_argument(
        "--concurrency",
        type=int,
        default=CONCURRENCY,
        help="Number of worker threads",
    )

    parser.add_argument(
        "--skewness",
        type=float,
        default=S,
        help="Zipf skewness for customer and warehouse selection",
    )

    parser.add_argument("--arrival-rate", type=float, default=None,
                        help="Open-loop logical workflows/s; omit for original closed-loop")
    parser.add_argument("--duration", type=float, default=300.0,
                        help="Fixed open-loop submission/measurement window in seconds")
    parser.add_argument("--max-inflight", type=int, default=128,
                        help="Open-loop execution cap; pool grows on demand, excess arrivals queue")
    parser.add_argument("--seed", type=int, default=42,
                        help="Open-loop customer sampling seed")
    parser.add_argument("--events-file", default=None,
                        help="Optional per-workflow JSONL output path (open-loop)")

    args = parser.parse_args()
    if args.arrival_rate is not None:
        if not math.isfinite(args.arrival_rate) or args.arrival_rate <= 0:
            parser.error("--arrival-rate must be finite and positive; use go-tpc alone for zero")
        if not math.isfinite(args.duration) or args.duration <= 0:
            parser.error("--duration must be finite and positive")
        if args.max_inflight <= 0:
            parser.error("--max-inflight must be positive")
        if args.seed < 0:
            parser.error("--seed must be nonnegative")
        if args.arrival_rate * args.duration < 1:
            parser.error("arrival rate * duration must schedule at least one workflow")


    if args.k <= 0:
        parser.error("--k must be greater than 0")

    if args.concurrency <= 0:
        parser.error("--concurrency must be greater than 0")

    if not np.isfinite(args.skewness):
        parser.error("--skewness must be finite")

    K = args.k
    CONCURRENCY = args.concurrency
    S = args.skewness
    return args


# ============================================================
# Main
# ============================================================

def main(args) -> list[asyncio.AbstractEventLoop]:
    global ELIGIBLE_CUSTOMERS
    global ELIGIBLE_CUSTOMER_WEIGHTS

    # Load customer pool before benchmark timing
    ELIGIBLE_CUSTOMERS = load_eligible_customers()

    # Zipfian weights within eligible customers
    ELIGIBLE_CUSTOMER_WEIGHTS = {}

    for group, ids in ELIGIBLE_CUSTOMERS.items():
        weights = ids.astype(float) ** (-S)
        weights /= weights.sum()
        ELIGIBLE_CUSTOMER_WEIGHTS[group] = weights

    # Keep references for both modes until DBOS.destroy(), even on errors.
    worker_loops = _openloop_worker_loops
    loops_lock = _openloop_worker_loops_lock

    shared_results: list[dict[str, Any]] = []
    results_lock = threading.Lock()

    threads: list[threading.Thread] = []
    started_at = time.perf_counter()

    try:
        open_stats = None
        if args.arrival_rate is not None:
            # Match PostgreSQL / No-CC customer ordering and arrival sequence.
            for group, ids in ELIGIBLE_CUSTOMERS.items():
                ids = np.sort(ids)
                ELIGIBLE_CUSTOMERS[group] = ids
                weights = ids.astype(float) ** (-S)
                ELIGIBLE_CUSTOMER_WEIGHTS[group] = weights / weights.sum()
            shared_results, wall_seconds, open_stats = run_open_loop(args)
        else:
            for thread_id in range(CONCURRENCY):
                thread = threading.Thread(
                    target=thread_worker,
                    args=(
                        thread_id,
                        shared_results,
                        results_lock,
                        worker_loops,
                        loops_lock,
                    ),
                    name=f"tpcc-dory-worker-{thread_id}",
                    daemon=False,
                )

                threads.append(thread)
                thread.start()

            for thread in threads:
                thread.join()

            wall_seconds = (
                time.perf_counter() - started_at
            )

        latencies = [
            result["latency_seconds"]
            for result in shared_results
        ]

        success_count = sum(
            result["status"] == "SUCCESS"
            for result in shared_results
        )

        failure_count = sum(
            result["status"] == "FAILED"
            for result in shared_results
        )

        no_order_count = sum(
            result["status"] == "NO_ORDER"
            for result in shared_results
        )

        latency_summary = (
            {
                "mean": float(np.mean(latencies)),
                "p50": float(np.percentile(latencies, 50)),
                "p95": float(np.percentile(latencies, 95)),
                "p99": float(np.percentile(latencies, 99)),
                "max": float(np.max(latencies)),
            }
            if latencies
            else None
        )

        summary = {
            "mode": "open_loop" if open_stats is not None else "closed_loop",
            "concurrency": args.max_inflight if open_stats is not None else CONCURRENCY,
            "workflows_per_thread": None if open_stats is not None else K,
            "skewness": S,
            "logical_workflow_count": open_stats["submitted_arrivals"] if open_stats is not None else CONCURRENCY * K,
            "completed_count": len(shared_results),
            "success_count": success_count,
            "failure_count": failure_count,
            "no_order_count": no_order_count,
            "wall_seconds": wall_seconds,
            "latency_seconds": latency_summary,
            "throughput": (
                success_count / wall_seconds
                if wall_seconds > 0
                else 0
            ),
        }

        if open_stats is not None:
            summary["open_loop"] = open_stats
            summary["cohort_success_rate"] = (success_count / len(shared_results)
                                              if shared_results else None)
            summary["cohort_goodput_including_drain"] = summary["throughput"]
            summary["counter_scope"] = "all submitted workflows, including drain"
            output_file = "baseline_tpcc_dory_openloop_history.txt"
        else:
            output_file = "baseline_tpcc_dory_history.txt"

        with open(
            output_file,
            "a",
            encoding="utf-8",
        ) as file:
            json.dump(
                summary,
                file,
                indent=2,
                default=str,
                ensure_ascii=False,
            )
            file.write("\n")

        print(f"Results saved to {output_file}")

        print(
            json.dumps(
                summary,
                indent=2,
                default=str,
            )
        )

        return worker_loops

    finally:
        for thread in threads:
            if thread.is_alive():
                thread.join()


# ============================================================
# Entry Point
# ============================================================

if __name__ == "__main__":
    args = parse_args()

    DBOS.launch()

    try:
        main(args)

    finally:
        DBOS.destroy()

        for loop in _openloop_worker_loops:
            if not loop.is_closed():
                loop.close()
