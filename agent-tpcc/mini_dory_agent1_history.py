
from __future__ import annotations

import argparse
import asyncio
import json
import os
import threading
import time
import uuid
from collections import defaultdict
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
WORKFLOW_DEADLINE = 900.0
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
        "dory": {
            "database_url": TPCC_DATABASE_URL,
            "tenant_id": "tpcc",
            "max_attempts": 3,
            "max_step_executions": 256,
            "deadline_seconds": WORKFLOW_DEADLINE,
            "compute_retry": {
                "max_attempts": 3,
                "interval_seconds": 1.0,
            },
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

1. You MUST call the place_new_order tool to create an order.

2. Inspect the customer's latest order and its order lines.

3. Retrieve item and inventory information, and select
   appropriate supply warehouses.

4. Every new order must contain 5-15 order lines,
   with quantities between 1 and 10 per line.

5. Prefer warehouses with healthier stock levels, but do not
   reject an order merely because stock is low.
   Follow standard TPC-C stock semantics.

6. Do not modify or cancel existing orders.

7. The benchmark selects only customers whose latest order
   contains at least five distinct items with stock records.
   Use item IDs from actual purchase history; do not invent
   item IDs or use fallback items.

8. After place_new_order succeeds, write the final report
   without calling more tools.

The order ID is assigned when the Dory workflow commits.
"""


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


def create_client() -> AsyncOpenAI:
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

def parse_args() -> None:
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

    args = parser.parse_args()

    if args.k <= 0:
        parser.error("--k must be greater than 0")

    if args.concurrency <= 0:
        parser.error("--concurrency must be greater than 0")

    if not np.isfinite(args.skewness):
        parser.error("--skewness must be finite")

    K = args.k
    CONCURRENCY = args.concurrency
    S = args.skewness


# ============================================================
# Main
# ============================================================

def main() -> list[asyncio.AbstractEventLoop]:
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

    worker_loops: list[asyncio.AbstractEventLoop] = []
    loops_lock = threading.Lock()

    shared_results: list[dict[str, Any]] = []
    results_lock = threading.Lock()

    threads: list[threading.Thread] = []
    started_at = time.perf_counter()

    try:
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
            "concurrency": CONCURRENCY,
            "workflows_per_thread": K,
            "skewness": S,
            "logical_workflow_count": CONCURRENCY * K,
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

        output_file = "baseline_tpcc_dory1_withfix2.txt"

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
    parse_args()

    DBOS.launch()

    loops: list[asyncio.AbstractEventLoop] = []

    try:
        loops = main()

    finally:
        DBOS.destroy()

        for loop in loops:
            if not loop.is_closed():
                loop.close()
