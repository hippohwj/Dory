import asyncio
import json
import os
import uuid

from dbos import DBOS, SetWorkflowID
from openai import AsyncOpenAI

from agents import (
    Agent,
    OpenAIChatCompletionsModel,
    set_default_openai_client,
    set_default_openai_api,
    set_tracing_disabled,
)

from mini_dbos_runner import MiniDBOSRunner
from connect import connect_db
from tpcc_context import TPCCContext
import time

import numpy as np
import threading
import argparse
from tpcc_observability import classify_error
from collections import defaultdict, Counter

rng = np.random.default_rng(42)
S = 1.2
K = 3
# number of tasks per thread
CONCURRENCY = 15
# number of threads
M = 3
# retry limit exponential backoff
customer_ids = np.arange(1, 3001)
FALLBACK_ITEMS = {}

# ============================================================
# 1. Configuration
# ============================================================

AGENT_TIMEOUT = 180.0
MAX_TURNS = 20

WAREHOUSE_ID = 1
DISTRICT_ID = 1
CUSTOMER_ID = 2


DBOS(
    config={
        "name": "tpcc-agent",
        "system_database_url": (
            "postgresql://junhaohu@localhost:5432/dbos_system"
        ),
        "log_level": "INFO",
        "console_log_level": "CRITICAL",
    }
)


from tpcc_dbos_baseline_tools import (
    DebugHooks,
    get_latest_pending_order,
    get_order_lines,
    get_item_details,
    find_alternative_warehouses,
    place_new_order,
    get_latest_order,
)


# ============================================================
# 2. OpenAI / OpenRouter Client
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

Missing customer purchase history is NOT a reason
to skip the order.

Use the database-verified fallback items provided
in the request whenever purchase history is missing.

You MUST invoke place_new_order before finishing.


9. Do not finish the task after constructing a plan.
    Call place_new_order to execute the plan.

"""
set_default_openai_api("chat_completions")
set_tracing_disabled(True)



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

# ============================================================
# 3. Agent
# ============================================================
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






# ============================================================
# 4. User Request
# ============================================================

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




# ============================================================
# 5. DBOS Durable Workflow
# ============================================================

async def run_one_attempt(
    thread_id: int,
    customer_id: int,
    logical_workflow_id: str,
    attempt: int,
    warehouse_id,
    district_id,
    metrics,
    fallback_item_ids
) -> dict:

    workflow_id = (
        f"{logical_workflow_id}-"
        f"attempt-{attempt}-"
        f"{uuid.uuid4()}"
    )

    request = REQUEST.format(
    customer_id=customer_id,
    warehouse_id=warehouse_id,
    district_id=district_id,
    fallback_item_ids=fallback_item_ids
)

    print(
        f"[ATTEMPT START] "
        f"thread={thread_id} "
        f"customer={customer_id} "
        f"attempt={attempt} "
        f"workflow={workflow_id}",
        flush=True,
    )

    with SetWorkflowID(workflow_id):
        handle = (
            await DBOS.start_workflow_async(
                supply_chain_workflow,
                request,
                warehouse_id,
                district_id,
                customer_id,
                metrics
            )
        )


    result = await handle.get_result()

    return {
        "workflow_id": workflow_id,
        "result": result,
    }


BASE_BACKOFF_SECONDS = 0.25
MAX_BACKOFF_SECONDS = 8.0

    # warehouse_id = random.randint(
    #         1,
    #         2,
    #     )
    # district_id = random.randint(
    #     1,
    #     3,
    # )
async def run_workflow_with_retry(
    thread_id: int,
    customer_id: int,
    warehouse_id: int,
    district_id: int
    
) -> dict:
    logical_workflow_id = (
        f"tpcc-thread-{thread_id}-"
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

    started_at = time.perf_counter()

    attempt_history = []

    import random
    metrics = {
        "llm_calls" : 0
    }
    for attempt in range(M + 1):
        try:
            execution = await run_one_attempt(
                thread_id=thread_id,
                customer_id=customer_id,
                logical_workflow_id=(
                    logical_workflow_id
                ),
                attempt=attempt,
                warehouse_id=warehouse_id,
                district_id=district_id,
                metrics= metrics,
                fallback_item_ids=fallback_item_ids
            )

            latency_seconds = (
                time.perf_counter()
                - started_at
            )

            print(
                f"[SUCCESS] thread={thread_id} "
                f"customer={customer_id} "
                f"attempt={attempt} "
                f"latency={latency_seconds:.2f}s",
                flush=True,
            )

            return {
                "status": "SUCCESS",
                "thread_id": thread_id,
                "customer_id": customer_id,
                "logical_workflow_id": (
                    logical_workflow_id
                ),
                "successful_workflow_id": (
                    execution["workflow_id"]
                ),
                "retry_count": attempt,
                "attempt_count": attempt + 1,
                "latency_seconds": (
                    latency_seconds
                ),
                "attempt_history": (
                    attempt_history
                ),
                "result": execution["result"],
                "place_new_order_calls": metrics["place_new_order_calls"],
                "llm_calls": metrics["llm_calls"]
            }

        except BaseException as exc:

            error_info = classify_error(exc)
            attempt_history.append({
                "attempt": attempt,
                **error_info,
            })
            retries_exhausted = (
                attempt >= M
            )

            if (
                retries_exhausted
            ):
                latency_seconds = (
                    time.perf_counter()
                    - started_at
                )

                print(
                    f"[FAILED] thread={thread_id} "
                    f"customer={customer_id} "
                    f"attempt={attempt} "
                    f"{type(exc).__name__}: {exc}",
                    flush=True,
                )
                
                return {
                    "status": "FAILED",
                    "thread_id": thread_id,
                    "customer_id": customer_id,
                    "logical_workflow_id": (
                        logical_workflow_id
                    ),
                    "retry_count": attempt,
                    "attempt_count": attempt + 1,
                    "latency_seconds": (
                        latency_seconds
                    ),
                    "attempt_history": (
                        attempt_history
                    ),
                    "error_type": (
                        type(exc).__name__
                    ),
                    "place_new_order_calls": metrics["place_new_order_calls"],
                    "error": str(exc),
                    "llm_calls": metrics["llm_calls"]
                }


            backoff_seconds = min(
                BASE_BACKOFF_SECONDS
                * (2 ** attempt),
                MAX_BACKOFF_SECONDS,
            )

            print(
                f"[RETRY] thread={thread_id} "
                f"customer={customer_id} "
                f"next_attempt={attempt + 1} "
                f"backoff={backoff_seconds:.3f}s "
                f"error={type(exc).__name__}: {exc}",
                flush=True,
            )

            await asyncio.sleep(
                backoff_seconds
            )


@DBOS.workflow()
async def supply_chain_workflow(
    request: str,
    warehouse_id: int,
    district_id: int,
    customer_id: int,
    metrics: dict[str, int],
) -> dict:

    print(
        "[DBOS WORKFLOW] Starting",
        flush=True,
    )

    # The DBOS version does not keep a transaction open
    # across LLM calls.
    #
    # Tools create their own short-lived connections.
    #
    # TPCCContext is reused only for the warehouse,
    # district, customer and agent state.
    conn = connect_db(
        autocommit=False
    )
    conn.begin_serializable()
    try:
        ctx = TPCCContext(
            conn=conn,
            warehouse_id=warehouse_id,
            district_id=district_id,
            customer_id=customer_id,
        )
        client = create_client()
        agent = create_agent(client)
        runner = MiniDBOSRunner(client)
        

        result = await asyncio.wait_for(
            runner.run(
                agent,
                request,
                context=ctx,
                hooks=DebugHooks(),
                max_turns=MAX_TURNS,
                metrics = metrics,
            ),
            timeout=AGENT_TIMEOUT,
        )
        conn.commit()
        print(
            "[DBOS WORKFLOW] Finished",
            flush=True,
        )

        return {
            "status": (
                "COMMITTED"
                if ctx.order_created
                else "NO_ORDER"
            ),
            "order_created": ctx.order_created,
            "agent_output": str(result.final_output),
            "warehouse_id": warehouse_id,
            "district_id": district_id,
            "customer_id": customer_id,
        }
    except BaseException:
        conn.rollback()
        raise

    finally:
        conn.close()
        await client.close()


# ============================================================
# 6. Start Workflow
# ============================================================



def thread_worker(
    thread_id: int,
    shared_results: list[dict],
    results_lock: threading.Lock,
    worker_loops: list[
        asyncio.AbstractEventLoop
    ],
    loops_lock: threading.Lock,
) -> None:
    worker_rng = np.random.default_rng(
        42 + thread_id
    )
   
    customer_ids_array = worker_rng.choice(
        customer_ids,
        size=K,
        replace=True,
        p=weights,
    )

    selected_customers = [
        int(customer_id)
        for customer_id
        in customer_ids_array
    ]

    print(
        f"[THREAD START] "
        f"thread={thread_id} "
        f"customers={selected_customers}",
        flush=True,
    )

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    with loops_lock:
        worker_loops.append(loop)

    local_results = []
    groups = [
    (w, d)
    for w in range(1, 21)
    for d in range(1, 11)
    ]
    rng = np.random.default_rng(42+thread_id)
    ranks = np.arange(1, len(groups) + 1)
    weight_wd = ranks.astype(float) ** (-S)
    weight_wd/= weight_wd.sum()
    try:
        for customer_id in selected_customers:
            idx = rng.choice(len(groups), p=weight_wd)
            warehouse_id, district_id = groups[idx]
            execution = loop.run_until_complete(
                run_workflow_with_retry(
                    thread_id=thread_id,
                    customer_id=customer_id,
                    warehouse_id=warehouse_id,
                    district_id=district_id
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

        print(
            f"[THREAD FINISHED] "
            f"thread={thread_id}",
            flush=True,
        )
        
def parse_args() -> argparse.Namespace:
    global K, CONCURRENCY, S, weights
    parser = argparse.ArgumentParser(
        description=(
            "Run concurrent TPC-C Agent workflows."
        )
    )

    parser.add_argument(
        "--k",
        type=int,
        default=K,
        help=(
            "Number of back-to-back workflows "
            "run by each thread."
        ),
    )

    parser.add_argument(
        "--concurrency",
        type=int,
        default=CONCURRENCY,
        help="Number of concurrent worker threads.",
    )
    
    parser.add_argument(
            "--skewness",
            type=float,
            default=S,
            help="Number of concurrent worker threads.",
        )

    args = parser.parse_args()

    if args.k <= 0:
        parser.error(
            "--k must be greater than 0"
        )

    if args.concurrency <= 0:
        parser.error(
            "--concurrency must be greater than 0"
        )

    K = args.k
    CONCURRENCY = args.concurrency
    S = args.skewness
    weights = customer_ids ** (-S)
    weights = weights / weights.sum()
    
    


def load_fallback_items(warehouse_id: int) -> list[int]:
    conn = connect_db(autocommit=True)
    try:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                """
                SELECT i.i_id AS item_id
                FROM item i
                JOIN stock s ON s.s_i_id = i.i_id
                WHERE s.s_w_id = ?
                ORDER BY i.i_id
                """,
                (warehouse_id,),
            )
            rows = cursor.fetchall()
        finally:
            cursor.close()
    finally:
        conn.close()

    item_ids = [int(row["item_id"]) for row in rows]

    if len(item_ids) < 10:
        raise RuntimeError("Not enough valid items")

    return item_ids


def main() -> None:
    global FALLBACK_ITEMS

    FALLBACK_ITEMS = {
        w: load_fallback_items(w)
        for w in range(1, 21)
    }

    worker_loops = []
    loops_lock = threading.Lock()
    shared_results = []
    results_lock = threading.Lock()

    threads = []
    started_time = time.perf_counter()
    for thread_id in range(
        CONCURRENCY
    ):
        thread = threading.Thread(
            target=thread_worker,
            args=(
                thread_id,
                shared_results,
                results_lock,
                worker_loops,
                loops_lock
            ),
            name=f"tpcc-worker-{thread_id}",
            daemon=False,
        )

        threads.append(thread)
        thread.start()

    for thread in threads:
        thread.join()
    total_latency = (
                        time.perf_counter()
                        - started_time
                    )
    
    success_count = sum(
        result["status"] == "SUCCESS"
        for result in shared_results
    )

    failure_count = sum(
        result["status"] == "FAILED"
        for result in shared_results
    )

    total_retries = sum(
        result.get("retry_count", 0)
        for result in shared_results
    )

    print("\n=== SUMMARY ===")
    latencies = [
        result["latency_seconds"]
        for result in shared_results
    ]
    
    llm_calls = [
        result["llm_calls"]
        for result in shared_results
    ]
    total_llm_calls = sum(
        llm_calls
    )   
    
    total_place_new_order_calls = sum(
    r["place_new_order_calls"]
    for r in shared_results
    )

    workflows_attempted_order = sum(
        r["place_new_order_calls"] > 0
        for r in shared_results
    )
    from collections import Counter

    all_errors = []

    for result in shared_results:
        for error in result.get("attempt_history", []):
            all_errors.append({
                "thread_id": result["thread_id"],
                "customer_id": result["customer_id"],
                "logical_workflow_id": result["logical_workflow_id"],
                **error,
            })


    errors_by_category = defaultdict(list)

    for result in shared_results:
        for error in result.get("attempt_history", []):
            category = error.get("category", "other_error")

            errors_by_category[category].append({
                "thread_id": result["thread_id"],
                "customer_id": result["customer_id"],
                "logical_workflow_id": result["logical_workflow_id"],
                **error,
            })

    categorized_errors = {}

    for category, errors in errors_by_category.items():
        categorized_errors[category] = {
            "count": len(errors),
            "by_sqlstate": dict(Counter(
                error["sqlstate"]
                for error in errors
                if error.get("sqlstate")
            )),
            "errors": errors,
        }
    summary = {
        "concurrency": CONCURRENCY,
        "workflows_per_thread": K,
        "max_retries": M,
        "logical_workflow_count": CONCURRENCY * K,
        "success_count": success_count,
        "failure_count": failure_count,
        "total_retries": total_retries,
        # "results": shared_results,
        "latency_seconds": {
            "mean": float(np.mean(latencies)),
            "p50": float(
                np.percentile(latencies, 50)
            ),
            "p95": float(
                np.percentile(latencies, 95)
            ),
            "p99": float(
                np.percentile(latencies, 99)
            ),
            "max": float(np.max(latencies)),
        },
        "throughput": (
            success_count / total_latency
            if total_latency > 0
            else 0
        ),
        "total_llm_calls": total_llm_calls,
        "total_place_new_order_calls": total_place_new_order_calls,
        "workflows_attempted_order": workflows_attempted_order,
        "skewness": S,
        "error": categorized_errors
    }

    output_file = "baseline_tpcc_postgre_witherror3.txt"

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



# ============================================================
# 7. Entry Point
# ============================================================

if __name__ == "__main__":
    parse_args()
    DBOS.launch()

    try:
        main()

    finally:
        DBOS.destroy()