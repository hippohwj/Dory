import asyncio
import os

from openai import AsyncOpenAI
from agents import (
    Agent,
    Runner,
    function_tool,
    set_default_openai_client,
    set_default_openai_api,
    set_tracing_disabled,
    OpenAIChatCompletionsModel,
)

from connect import connect_db


# ============================================================
# OpenRouter configuration
# ============================================================

client = AsyncOpenAI(
    api_key=os.environ["OPENROUTER_API_KEY"],
    base_url=os.environ["OPENAI_BASE_URL"],
)

set_default_openai_client(client)
set_default_openai_api("chat_completions")
set_tracing_disabled(True)


# ============================================================
# Database tools
# ============================================================

@function_tool
def get_stock(warehouse_id: int, item_id: int) -> dict:
    """Get the current stock quantity for an item in a warehouse."""

    print(
        f"[TOOL CALLED] get_stock("
        f"warehouse_id={warehouse_id}, item_id={item_id})"
    )

    conn = connect_db(autocommit=True)

    try:
        cursor = conn.cursor(dictionary=True)

        try:
            cursor.execute(
                """
                SELECT
                    s_w_id,
                    s_i_id,
                    s_quantity
                FROM stock
                WHERE s_w_id = %s
                  AND s_i_id = %s
                """,
                (warehouse_id, item_id),
            )

            row = cursor.fetchone()

            if row is None:
                return {
                    "found": False,
                    "warehouse_id": warehouse_id,
                    "item_id": item_id,
                }

            return {
                "found": True,
                "warehouse_id": row["s_w_id"],
                "item_id": row["s_i_id"],
                "quantity": row["s_quantity"],
            }

        finally:
            cursor.close()

    finally:
        conn.close()


@function_tool
def get_alternative_warehouses(
    item_id: int,
    exclude_warehouse_id: int,
    required_quantity: int,
) -> dict:
    """
    Find alternative warehouses with sufficient stock
    for the requested item and quantity.
    """

    print(
        f"[TOOL CALLED] get_alternative_warehouses("
        f"item_id={item_id}, "
        f"exclude_warehouse_id={exclude_warehouse_id}, "
        f"required_quantity={required_quantity})"
    )

    conn = connect_db(autocommit=True)

    try:
        cursor = conn.cursor(dictionary=True)

        try:
            cursor.execute(
                """
                SELECT
                    s_w_id,
                    s_i_id,
                    s_quantity
                FROM stock
                WHERE s_i_id = %s
                  AND s_w_id <> %s
                  AND s_quantity >= %s
                ORDER BY s_quantity DESC
                LIMIT 20
                """,
                (
                    item_id,
                    exclude_warehouse_id,
                    required_quantity,
                ),
            )

            rows = cursor.fetchall()

            return {
                "item_id": item_id,
                "required_quantity": required_quantity,
                "warehouses": [
                    {
                        "warehouse_id": row["s_w_id"],
                        "quantity": row["s_quantity"],
                    }
                    for row in rows
                ],
            }

        finally:
            cursor.close()

    finally:
        conn.close()


# ============================================================
# Agent
# ============================================================

agent = Agent(
    name="Warehouse Agent",
    model=OpenAIChatCompletionsModel(
        model=os.environ["OPENAI_MODEL"],
        openai_client=client,
    ),
    instructions=(
        "You are a warehouse inventory agent working with "
        "a real TPC-C PostgreSQL database. "

        "Always call get_stock to check the requested warehouse. "

        "If the requested warehouse has insufficient stock, "
        "call get_alternative_warehouses to find other warehouses. "

        "Recommend a warehouse that has sufficient stock. "

        "Use only inventory data returned by tools. "
        "Never invent warehouse IDs or stock quantities. "

        "If no warehouse has sufficient stock, explain that "
        "no suitable warehouse was found. "

        "Do not modify the database."
    ),
    tools=[
        get_stock,
        get_alternative_warehouses,
    ],
)


# ============================================================
# Main
# ============================================================

async def main():
    print("Starting warehouse agent...")

    result = await Runner.run(
        agent,
        (
            "Customer needs 20 units of item 100 "
            "from Warehouse 1. "
            "Check inventory and find a suitable warehouse."
        ),
    )

    print("\nAgent result:")
    print(result.final_output)


if __name__ == "__main__":
    asyncio.run(main())