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

from mini_dory_runner import MiniDoryRunner

from tpcc_context import TPCCContext


# ============================================================
# 1. Configuration
# ============================================================

# One run of the agent loop: prepare, or a repair that calls the model.
AGENT_TIMEOUT = 180.0
# The whole Dory workflow: every attempt, validate and repair.
WORKFLOW_DEADLINE = 900.0
MAX_TURNS = 20

WAREHOUSE_ID = 1
DISTRICT_ID = 1
CUSTOMER_ID = 2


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
            # No max_validations: while others commit on the
            # database, Dory validates again until the deadline.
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


from mini_dory_tools import (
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

10. Explain the sourcing decision. After
    place_new_order succeeds, write the final
    report without calling more tools. The order
    ID is assigned when the workflow commits and
    is reported by the system, not by you.

Important TPC-C semantics:

- Item names are randomly generated strings.
  Do not infer product categories from their names.

- Stock quantities follow TPC-C semantics.
  They are not strict available-to-promise inventory.

- Low stock is an operational consideration,
  not necessarily a reason the NewOrder operation
  must fail.

- The whole task commits as one transaction
  when you finish; a successful place_new_order
  becomes durable then.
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
You are an internal supply chain operations agent for a wholesale distribution company.

Prepare a follow-up order for Customer 2 (Warehouse 1, District 1), based on the customer's latest order.

First, retrieve the latest order and its order lines. Select 5 candidate products from the customer's recent purchase history.

Use a local-first sourcing strategy. Prefer Warehouse 1 when its inventory is reasonably sufficient. Investigate 
alternative warehouses only when necessary, and consider no more than two candidate supply warehouses per product.

Avoid exhaustive inventory searches. The objective is to prepare a reasonable, feasible follow-up order rather than 
globally optimize inventory allocation.

Adjust quantities to avoid unnecessarily depleting scarce stock. Each order line must have a quantity between 1 and 10.

Once a feasible order with 5 lines has been identified, place it using the standard TPC-C NewOrder operation. Do not modify 
existing orders.

If a feasible order cannot be prepared, explain the constraints instead of placing an order.

Report the selected products, quantities, supply warehouses, and the reasoning behind the sourcing decisions.
"""


# ============================================================
# 5. DBOS Durable Workflow
# ============================================================

@DBOS.workflow(dory=True)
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

    # Under Dory the workflow is one transaction: its db
    # steps are rolled back until it commits, and no
    # transaction stays open across model calls.
    #
    # TPCCContext is reused only for the warehouse,
    # district, customer and agent state.

    ctx = TPCCContext(
        conn=None,
        warehouse_id=warehouse_id,
        district_id=district_id,
        customer_id=customer_id,
    )

    result = await asyncio.wait_for(
        MiniDoryRunner.run(
            agent,
            request,
            context=ctx,
            hooks=DebugHooks(),
            max_turns=MAX_TURNS,
        ),
        timeout=AGENT_TIMEOUT,
    )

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
        "order_id": (
            ctx.new_order_result["order_id"]
            if ctx.order_created
            else None
        ),
        "new_order": ctx.new_order_result,
        "agent_output": str(result.final_output),
        "warehouse_id": warehouse_id,
        "district_id": district_id,
        "customer_id": customer_id,
    }


# ============================================================
# 6. Start Workflow
# ============================================================
import time
async def main():
    workflow_id = f"tpcc-{uuid.uuid4()}"

    print(
        "[DBOS] Starting Dory workflow:",
        workflow_id,
        flush=True,
    )
    started_at = time.perf_counter()
    with SetWorkflowID(workflow_id):
        result = await supply_chain_workflow(
            REQUEST,
            WAREHOUSE_ID,
            DISTRICT_ID,
            CUSTOMER_ID,
        )
    finished_at = time.perf_counter()
    latency_seconds = (
            finished_at - started_at
        )

    print("\n=== LATENCY ===")
    print(
            json.dumps(
                {
                    "workflow_id": workflow_id,
                    "latency_seconds": (
                        latency_seconds
                    ),
                    "latency_ms": (
                        latency_seconds * 1000
                    ),
                },
                indent=2,
            )
        )

    print("\n=== WORKFLOW ID ===")
    print(workflow_id)

    print("\n=== WORKFLOW RESULT ===")
    print(
        json.dumps(
            result,
            indent=2,
            default=str,
        )
    )

    print("\n=== AGENT OUTPUT ===")
    print(result["agent_output"])
    


# ============================================================
# 7. Entry Point
# ============================================================

if __name__ == "__main__":

    DBOS.launch()

    try:
        asyncio.run(main())

    finally:
        DBOS.destroy()
