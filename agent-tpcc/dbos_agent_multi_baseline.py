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

client = AsyncOpenAI(
    api_key=os.environ["OPENROUTER_API_KEY"],
    base_url=os.environ["OPENAI_BASE_URL"],
    timeout=60.0,
    max_retries=0,
)

set_default_openai_client(client)
set_default_openai_api("chat_completions")
set_tracing_disabled(True)


# ============================================================
# 3. Agent
# ============================================================

agent = Agent(
    name="TPC-C Supply Chain Agent",

    model=OpenAIChatCompletionsModel(
        model=os.environ["OPENAI_MODEL"],
        openai_client=client,
    ),

    instructions="""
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
""",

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


# ============================================================
# 6. Start Workflow
# ============================================================

async def main():
    customer_ids_array = rng.choice(
        customer_ids,
        size=K,
        p=weights,
    )
    semaphore = asyncio.Semaphore(CONCURRENCY)

    async def worker(customer_id: int):

        async with semaphore:

            workflow_id = f"tpcc-{uuid.uuid4()}"
            started_at = time.perf_counter()

            print(
                f"[START] workflow={workflow_id} "
                f"customer={customer_id}",
                flush=True,
            )

            # Use the selected customer in the request.
            request = REQUEST.format(
                customer_id=customer_id,
                warehouse_id=WAREHOUSE_ID,
                district_id=DISTRICT_ID,
            )

            try:
                with SetWorkflowID(workflow_id):
                    handle = await DBOS.start_workflow_async(
                        supply_chain_workflow,
                        request,
                        WAREHOUSE_ID,
                        DISTRICT_ID,
                        customer_id,
                    )

                result = await handle.get_result()

                latency_seconds = (
                    time.perf_counter() - started_at
                )

                print(
                    f"[SUCCESS] customer={customer_id} "
                    f"latency={latency_seconds:.2f}s",
                    flush=True,
                )

                return {
                    "workflow_id": workflow_id,
                    "customer_id": customer_id,
                    "status": result["status"],
                    "latency_seconds": latency_seconds,
                    "result": result,
                }

            except Exception as e:

                latency_seconds = (
                    time.perf_counter() - started_at
                )

                print(
                    f"[FAILED] customer={customer_id}: {e}",
                    flush=True,
                )

                return {
                    "workflow_id": workflow_id,
                    "customer_id": customer_id,
                    "status": "FAILED",
                    "latency_seconds": latency_seconds,
                    "error": str(e),
                }

    tasks = [
        worker(int(customer_id))
        for customer_id in customer_ids_array
    ]

    results = await asyncio.gather(*tasks)

    print("\n=== SUMMARY ===")
    print(json.dumps(results, indent=2, default=str))



# ============================================================
# 7. Entry Point
# ============================================================

if __name__ == "__main__":

    DBOS.launch()

    try:
        asyncio.run(main())

    finally:
        DBOS.destroy()