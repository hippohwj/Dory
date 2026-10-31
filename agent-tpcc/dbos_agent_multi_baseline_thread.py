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

rng = np.random.default_rng(42)
S = 1.2
K = 3
# number of tasks per thread
CONCURRENCY = 15
# number of threads
M = 1 
# retry limit exponential backoff
customer_ids = np.arange(1, 3001)
weights = customer_ids ** (-S)
weights = weights / weights.sum()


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


AGENT_INSTRUCTIONS="""
You are an internal supply chain operations agent
operating on a TPC-C database.

Your task is to interpret operational requirements,
investigate customer orders and warehouse inventory,
and decide whether to create a follow-up order.

Rules:

1. Inspect the customer's latest order first.

2. Inspect its order lines and retrieve relevant
   item and inventory information.

3. Evaluate stock availability across warehouses.

4. Prefer warehouses with healthier stock levels
   when choosing supply warehouses.

5. Select a reasonable set of products and quantities
   based on the operational request and database facts.

6. Any new order must contain 5-15 order lines,
   with quantities between 1 and 10 per line.

7. Use the existing place_new_order tool.
   Do not modify or cancel the original order.

8. If no reasonable plan exists, explain why
   and do not create an order.

9. Never invent item IDs, prices, quantities,
   warehouse IDs, or order status.

10. Explain the sourcing decision and report
    the resulting order ID if one was created.

Important TPC-C semantics:

- Item names are randomly generated strings.
  Do not infer product categories from their names.

- Stock quantities follow TPC-C semantics.
  They are not strict available-to-promise inventory.

- Low stock is an operational consideration,
  not necessarily a reason the NewOrder operation
  must fail.

- Database tools execute in independent short
  transactions, not one long transaction.

- A successful place_new_order call commits
  its database changes immediately.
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

The operations team is preparing a follow-up order
for Customer {customer_id} (Warehouse {warehouse_id}, District {district_id}), who is
expected to continue purchasing products from
their recent orders.

Review the customer's latest order and
investigate the inventory levels of its items
across warehouses.

Identify which products can be supplied with
relatively low inventory pressure and which
may place excessive pressure on available stock.

Prepare a follow-up order using a reasonable
selection of products from the customer's
recent purchase history.

Prefer warehouses with healthier inventory
levels, avoid unnecessarily depleting scarce
stock, and adjust quantities when appropriate.

If a feasible order can be prepared, place it
using the standard TPC-C NewOrder operation.

The order must contain 5-15 order lines,
with quantities between 1 and 10 per line.

Do not modify existing orders.

If inventory conditions do not support a
reasonable follow-up order, explain the
constraints instead of placing an order.

Report the selected products, quantities,
supply warehouses, and reasoning behind
the sourcing decisions.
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
    district_id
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
            )
        )


    result = await handle.get_result()

    return {
        "workflow_id": workflow_id,
        "result": result,
    }


BASE_BACKOFF_SECONDS = 0.25
MAX_BACKOFF_SECONDS = 8.0

async def run_workflow_with_retry(
    thread_id: int,
    customer_id: int,
) -> dict:
    logical_workflow_id = (
        f"tpcc-thread-{thread_id}-"
        f"customer-{customer_id}-"
        f"{uuid.uuid4()}"
    )

    started_at = time.perf_counter()

    attempt_history = []

    import random
    warehouse_id = random.randint(
            1,
            10,
        )
    district_id = random.randint(
        1,
        10,
    )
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
                district_id=district_id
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
            }

        except BaseException as exc:

            attempt_history.append({
                "attempt": attempt,
                "error_type": (
                    type(exc).__name__
                ),
                "error": str(exc),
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
                    "error": str(exc),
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

    try:
        for customer_id in selected_customers:
            execution = loop.run_until_complete(
                run_workflow_with_retry(
                    thread_id=thread_id,
                    customer_id=customer_id,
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
        
def main() -> None:
    worker_loops = []
    loops_lock = threading.Lock()
    shared_results = []
    results_lock = threading.Lock()

    threads = []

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

    print(
        json.dumps(
            {
                "concurrency": CONCURRENCY,
                "workflows_per_thread": K,
                "max_retries": M,
                "logical_workflow_count": (
                    CONCURRENCY * K
                ),
                "success_count": (
                    success_count
                ),
                "failure_count": (
                    failure_count
                ),
                "total_retries": (
                    total_retries
                ),
                "results": shared_results,
            },
            indent=2,
            default=str,
        )
    )



# ============================================================
# 7. Entry Point
# ============================================================

if __name__ == "__main__":

    DBOS.launch()

    try:
        main()

    finally:
        DBOS.destroy()