
import asyncio
import os

from openai import AsyncOpenAI
from agents import (
    Agent,
    Runner,
    OpenAIChatCompletionsModel,
    set_default_openai_client,
    set_default_openai_api,
    set_tracing_disabled,
)

from connect import connect_db
from tpcc_context import TPCCContext

from tpcc_tools import (
    DebugHooks,
    get_latest_pending_order,
    get_order_lines,
    get_item_details,
    find_alternative_warehouses,
    place_new_order,
)

from dbos import DBOS, SetWorkflowID

client = AsyncOpenAI(
    api_key=os.environ["OPENROUTER_API_KEY"],
    base_url=os.environ["OPENAI_BASE_URL"],
    timeout=60.0,
    max_retries=0,
)

set_default_openai_client(client)
set_default_openai_api("chat_completions")
set_tracing_disabled(True)

print("start agent interaction")
agent = Agent(
    name="TPC-C Order Reallocation Agent",
    model=OpenAIChatCompletionsModel(
        model=os.environ["OPENAI_MODEL"],
        openai_client=client,
    ),
    instructions="""
You are an agent operating on a TPC-C database.

Your job is to interpret a customer's natural-language policy and
create a new order using the available database tools.

Rules:
1. Always inspect the customer's latest pending order first.
2. Inspect every order line and compare quantities and prices.
3. Interpret the customer's preference about importance and expense.
   Do not automatically equate highest quantity with best choice.
4. Find a supply warehouse different from the original warehouse.
5. Use the original order's historical line total as a reference
   spending cap. Do not treat it as a refund or credit.
6. Never exceed the budget. Respect TPC-C quantity limits.
7. Do not modify or cancel the original order.
8. If no suitable plan exists, explain why and do not order.
9. Explain why you selected the item and warehouse.

Important:
The TPC-C item names are random strings. Do not infer product
categories or other properties from them.

Stock quantities follow TPC-C semantics and are not strict
available-to-promise inventory.

All database tools share one transaction.
Do not assume that a tool result has been committed until
the workflow completes successfully.

Use tools to obtain facts. Never invent prices, quantities,
warehouses, or order status.

A single order line can contain at most 10 units.
If the budget can afford more than 10 units, choose 10.
Never attempt to create an order line with quantity > 10.
""",
    tools=[
        get_latest_pending_order,
        get_order_lines,
        get_item_details,
        find_alternative_warehouses,
        place_new_order,
    ],
)

request_0 = f"""
Customer identity:
- Warehouse: 
- District: 
- Customer ID: 

You are an internal order operations agent for a wholesale distribution company.

A customer (Warehouse 1, District 1, Customer 2) has submitted the following request:

"We need another shipment based on our latest pending order, but the previous selection was too expensive. 
Please retain a reasonable selection of products, avoid the most expensive items, 
and use inventory from other warehouses where possible. Keep the overall cost under control 
and do not disturb our existing order."

Investigate the customer's order history and current inventory. Determine an appropriate course of 
action using the available database tools.
If a new order is necessary, it must satisfy the TPC-C NewOrder requirements, including 5–15 order 
lines and quantities between 1 and 10 per line. Do not modify the original order.

If the request cannot be fulfilled safely, explain the constraints instead of performing an invalid database operation.
"""


async def main():
    warehouse_id = 1
    district_id = 1
    customer_id = 2

    request = f"""



You are an internal supply chain operations agent for a wholesale distribution company.

The operations team is preparing a follow-up replenishment order for Customer 2 (Warehouse 1, District 1), who is expected to continue purchasing products from their recent orders.

Review the customer's latest order and investigate the inventory levels of the ordered items across warehouses. Identify which products can be reliably supplied for the next shipment and which may place excessive pressure on available inventory.

Prepare a follow-up order using a reasonable selection of products from the customer's recent purchase history. Prefer warehouses with healthier inventory levels, avoid unnecessarily depleting scarce stock, and adjust order quantities when appropriate.

If a feasible order can be prepared, place it using the standard TPC-C NewOrder operation. The order must contain 5–15 order lines, with quantities between 1 and 10 per line.

Do not modify existing orders. If inventory conditions do not support a reasonable follow-up order, explain the constraints instead of placing an order.

Report the selected products, quantities, supply warehouses, and the reasoning behind the sourcing decisions.
"""

    # One connection for the entire agent workflow.
    conn = connect_db(autocommit=False)

    ctx = TPCCContext(
        conn=conn,
        warehouse_id=warehouse_id,
        district_id=district_id,
        customer_id=customer_id,
    )

    try:
        # Begin one SERIALIZABLE transaction before any tool executes.
        conn.begin_serializable()

        print("[AGENT] Starting Runner.run()", flush=True)

        result = await asyncio.wait_for(
            Runner.run(
                agent,
                request,
                context=ctx,
                hooks=DebugHooks(),
                max_turns=20,
            ),
            timeout=180.0,
        )

        print("[AGENT] Runner finished", flush=True)

        if ctx.order_created:
            # All tool reads and writes belong to this transaction.
            conn.commit()
            print("\n=== TRANSACTION COMMITTED ===")
        else:
            # No new order was created.
            conn.rollback()
            print("\n=== TRANSACTION ROLLED BACK (NO ORDER) ===")

        print("\n=== Agent Result ===")
        print(result.final_output)

    except Exception:
        # Also handles failures raised during COMMIT.
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    asyncio.run(main())
