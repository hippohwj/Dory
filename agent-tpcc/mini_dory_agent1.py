from __future__ import annotations

import argparse
import asyncio
import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import numpy as np
from agents import (
    Agent,
    OpenAIChatCompletionsModel,
    set_tracing_disabled,
)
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

CUSTOMER_IDS = np.arange(
    1,
    3001,
)

WEIGHTS: np.ndarray | None = None


FALLBACK_ITEMS: dict[int, list[int]] = {}


WAREHOUSE_IDS = tuple(range(1, 21))
DISTRICT_IDS = tuple(range(1, 11))


TPCC_DATABASE_URL = os.environ.get(
    "TPCC_DATABASE_URL",
    (
        "postgresql+psycopg://"
        "junhaohu@localhost:5432/tpcc"
    ),
)

SYSTEM_DATABASE_URL = os.environ.get(
    "DORY_SYSTEM_DATABASE_URL",
    (
        "postgresql+psycopg://"
        "junhaohu@localhost:5432/dbos_system"
    ),
)


DBOS(
    config={
        "name": "tpcc-agent",
        "system_database_url": (
            SYSTEM_DATABASE_URL
        ),
        "dory": {
            "database_url": TPCC_DATABASE_URL,
            "tenant_id": "tpcc",
            "max_attempts": 3,
            "max_step_executions": 256,
            "deadline_seconds": (
                WORKFLOW_DEADLINE
            ),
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


AGENT_INSTRUCTIONS = """
You are an internal supply chain operations agent
operating on a TPC-C database.

Your task is to investigate a customer's previous orders,
evaluate inventory availability, and CREATE a follow-up order.

Mandatory requirements:

1. You MUST attempt to create a new order using
   the place_new_order tool.

2. Inspect the customer's latest order and its order lines.

3. Retrieve item and inventory information, and select
   appropriate supply warehouses.

4. Every new order must contain 5-15 order lines,
   with quantities between 1 and 10 per line.

5. Prefer warehouses with healthier stock levels,
   but do not reject an order merely because stock is low.
   Follow standard TPC-C stock semantics.

6. Do not modify or cancel existing orders.

7. Missing customer purchase history is not a reason
   to skip the order. Use the database-verified fallback
   items provided in the request.

8. You MUST invoke place_new_order before finishing.

9. After place_new_order succeeds, write the final
   report without calling more tools.

The order ID is assigned when the Dory workflow commits.
"""


REQUEST = """
You are an internal supply chain operations agent
for a wholesale distribution company.

Create a new follow-up order for Customer {customer_id}
(Warehouse {warehouse_id}, District {district_id}).

You MUST successfully place a new order.

First, inspect the customer's latest order and its
order lines, then investigate relevant inventory.

If the customer has no previous orders, use the
following database-verified items instead:

Fallback Item IDs: {fallback_item_ids}

These items have already been verified to exist in
the database and have stock records in Warehouse
{warehouse_id}.

When using fallback items:
- Select all 10 provided item IDs.
- Order quantity 1 for each item.
- Use Warehouse {warehouse_id} as the supply warehouse.
- Call place_new_order to execute the purchase.

If the customer has previous orders, prefer items
from their purchase history and investigate inventory.
If fewer than 5 suitable historical items are available,
supplement them using the fallback items.

Every order must contain 5-15 order lines.
Each quantity must be between 1 and 10.

Low stock alone is not a reason to skip ordering.
Follow standard TPC-C NewOrder stock semantics.

Do not finish by merely proposing an order.
You MUST call place_new_order.

Only report success after the order is created.
"""


def create_client() -> AsyncOpenAI:
    return AsyncOpenAI(
        api_key=os.environ[
            "OPENROUTER_API_KEY"
        ],
        base_url=os.environ[
            "OPENAI_BASE_URL"
        ],
        timeout=60.0,
        max_retries=0,
    )


def create_agent(
    client: AsyncOpenAI,
) -> Agent:
    return Agent(
        name="TPC-C Supply Chain Agent",
        model=OpenAIChatCompletionsModel(
            model=os.environ[
                "OPENAI_MODEL"
            ],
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


def load_fallback_items(
    warehouse_id: int,
) -> list[int]:
    engine = create_engine(
        TPCC_DATABASE_URL
    )

    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    """
                    SELECT i.i_id AS item_id
                    FROM item AS i
                    JOIN stock AS s
                      ON s.s_i_id = i.i_id
                    WHERE s.s_w_id = :warehouse_id
                    ORDER BY i.i_id
                    """
                ),
                {
                    "warehouse_id": (
                        warehouse_id
                    )
                },
            ).all()

    finally:
        engine.dispose()

    item_ids = [
        int(row.item_id)
        for row in rows
    ]

    if len(item_ids) < 10:
        print(
        f"warehouse={warehouse_id}, "
        f"valid_items={len(item_ids)}",
        flush=True
    )
        raise RuntimeError(
            "Not enough fallback items for "
            f"warehouse {warehouse_id}"
        )

    return item_ids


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
            "[DORY WORKFLOW] Finished "
            f"customer={customer_id}",
            flush=True,
        )

        return {
            "status": (
                "COMMITTED"
                if context.order_created
                else "NO_ORDER"
            ),
            "order_created": (
                context.order_created
            ),
            "order_id": (
                context.new_order_result[
                    "order_id"
                ]
                if context.order_created
                else None
            ),
            "new_order": (
                context.new_order_result
            ),
            "agent_output": str(
                run_result.final_output
            ),
            "agent_turns": (
                run_result.turns
            ),
            "warehouse_id": (
                warehouse_id
            ),
            "district_id": (
                district_id
            ),
            "customer_id": (
                customer_id
            ),
        }

    finally:
        await client.close()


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
    rng = np.random.default_rng(
                uuid.uuid4().int & ((1 << 63) - 1)
            )
        
    fallback_items = rng.choice(
                FALLBACK_ITEMS[warehouse_id],
                size=10,
                replace=False,
            ).tolist()
        
    fallback_item_ids=", ".join(
            str(i) for i in fallback_items
            )

    request = REQUEST.format(
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        district_id=district_id,
        fallback_item_ids=fallback_item_ids
    )

    print(
        f"[WORKFLOW START] "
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
            result = (
                await supply_chain_workflow(
                    request,
                    warehouse_id,
                    district_id,
                    customer_id,
                )
            )

        latency_seconds = (
            time.perf_counter()
            - started_at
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
            "latency_seconds": (
                latency_seconds
            ),
            "result": result,
        }

    except Exception as exc:
        latency_seconds = (
            time.perf_counter()
            - started_at
        )

        print(
            "[FAILED] "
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
            "latency_seconds": (
                latency_seconds
            ),
            "error_type": (
                type(exc).__name__
            ),
            "error": str(exc),
        }


def thread_worker(
    thread_id: int,
    shared_results: list[dict[str, Any]],
    results_lock: threading.Lock,
    worker_loops: list[
        asyncio.AbstractEventLoop
    ],
    loops_lock: threading.Lock,
) -> None:
    worker_rng = np.random.default_rng(
        42 + thread_id
    )

    assert WEIGHTS is not None

    selected_customers = (
        worker_rng.choice(
            CUSTOMER_IDS,
            size=K,
            replace=True,
            p=WEIGHTS,
        )
    )

    groups = [
        (warehouse_id, district_id)
        for warehouse_id
        in WAREHOUSE_IDS
        for district_id
        in DISTRICT_IDS
    ]

    ranks = np.arange(
        1,
        len(groups) + 1,
    )

    group_weights = (
        ranks.astype(float) ** (-S)
    )

    group_weights /= (
        group_weights.sum()
    )

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)


    with loops_lock:
        worker_loops.append(loop)

    local_results: list[
        dict[str, Any]
    ] = []

    try:
        for customer in (
            selected_customers
        ):
            group_index = int(
                worker_rng.choice(
                    len(groups),
                    p=group_weights,
                )
            )

            warehouse_id, district_id = (
                groups[group_index]
            )

            execution = (
                loop.run_until_complete(
                    run_one_workflow(
                        thread_id=thread_id,
                        customer_id=int(
                            customer
                        ),
                        warehouse_id=(
                            warehouse_id
                        ),
                        district_id=(
                            district_id
                        ),
                    )
                )
            )

            local_results.append(
                execution
            )

    finally:
        with results_lock:
            shared_results.extend(
                local_results
            )

        asyncio.set_event_loop(None)

        print(
            f"[THREAD FINISHED] "
            f"thread={thread_id}",
            flush=True,
        )


def parse_args() -> None:
    global K, CONCURRENCY, S, WEIGHTS

    parser = argparse.ArgumentParser(
        description=(
            "Run concurrent Dory TPC-C "
            "agent workflows"
        )
    )

    parser.add_argument(
        "--k",
        type=int,
        default=K,
        help=(
            "Number of sequential workflows "
            "per thread"
        ),
    )

    parser.add_argument(
        "--concurrency",
        type=int,
        default=CONCURRENCY,
        help=(
            "Number of worker threads"
        ),
    )

    parser.add_argument(
        "--skewness",
        type=float,
        default=S,
        help=(
            "Zipf skewness for customer "
            "and warehouse selection"
        ),
    )

    args = parser.parse_args()

    if args.k <= 0:
        parser.error(
            "--k must be greater than 0"
        )

    if args.concurrency <= 0:
        parser.error(
            "--concurrency must be "
            "greater than 0"
        )

    if not np.isfinite(
        args.skewness
    ):
        parser.error(
            "--skewness must be finite"
        )

    K = args.k
    CONCURRENCY = (
        args.concurrency
    )
    S = args.skewness

    WEIGHTS = (
        CUSTOMER_IDS.astype(float)
        ** (-S)
    )

    WEIGHTS /= WEIGHTS.sum()


def main() -> list[
    asyncio.AbstractEventLoop
]:
    global FALLBACK_ITEMS

    FALLBACK_ITEMS = {
        warehouse_id: (
            load_fallback_items(
                warehouse_id
            )
        )
        for warehouse_id
        in WAREHOUSE_IDS
    }

    worker_loops: list[
        asyncio.AbstractEventLoop
    ] = []

    loops_lock = threading.Lock()

    shared_results: list[
        dict[str, Any]
    ] = []

    results_lock = (
        threading.Lock()
    )

    threads: list[
        threading.Thread
    ] = []

    started_at = (
        time.perf_counter()
    )

    try:
        for thread_id in range(
            CONCURRENCY
        ):
            thread = (
                threading.Thread(
                    target=thread_worker,
                    args=(
                        thread_id,
                        shared_results,
                        results_lock,
                        worker_loops,
                        loops_lock,
                    ),
                    name=(
                        f"tpcc-dory-worker-"
                        f"{thread_id}"
                    ),
                    daemon=False,
                )
            )

            threads.append(
                thread
            )

            thread.start()

        for thread in threads:
            thread.join()

        wall_seconds = (
            time.perf_counter()
            - started_at
        )

        latencies = [
            result[
                "latency_seconds"
            ]
            for result
            in shared_results
        ]

        success_count = sum(
            result["status"]
            == "SUCCESS"
            for result
            in shared_results
        )

        failure_count = sum(
            result["status"]
            == "FAILED"
            for result
            in shared_results
        )

        no_order_count = sum(
            result["status"]
            == "NO_ORDER"
            for result
            in shared_results
        )

        latency_summary = (
            {
                "mean": float(
                    np.mean(
                        latencies
                    )
                ),
                "p50": float(
                    np.percentile(
                        latencies,
                        50,
                    )
                ),
                "p95": float(
                    np.percentile(
                        latencies,
                        95,
                    )
                ),
                "p99": float(
                    np.percentile(
                        latencies,
                        99,
                    )
                ),
                "max": float(
                    np.max(
                        latencies
                    )
                ),
            }
            if latencies
            else None
        )

        summary = {
            "concurrency": (
                CONCURRENCY
            ),
            "workflows_per_thread": K,
            "skewness": S,
            "logical_workflow_count": (
                CONCURRENCY * K
            ),
            "completed_count": (
                len(shared_results)
            ),
            "success_count": (
                success_count
            ),
            "failure_count": (
                failure_count
            ),
            "no_order_count": (
                no_order_count
            ),
            "wall_seconds": (
                wall_seconds
            ),
            "latency_seconds": (
                latency_summary
            ),
            "throughput": (
                success_count
                / wall_seconds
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
        


if __name__ == "__main__":
    parse_args()

    DBOS.launch()

    loops: list[
        asyncio.AbstractEventLoop
    ] = []

    try:
        loops = main()

    finally:
        DBOS.destroy()

        for loop in loops:
            if not loop.is_closed():
                loop.close()