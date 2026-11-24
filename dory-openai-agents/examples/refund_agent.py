"""The refund agent of design §5 as a program of the OpenAI Agents SDK that
Dory runs: each run commits once, like one database transaction, or not at
all.

The program is written for the SDK alone: an agent, three @function_tool
tools that each run their SQL in a transaction of their own, on SQLAlchemy
sessions, and Runner.run. The SDK hosts Dory here beside DBOS and
LangGraph, not through them; dory-dbos and dory-langgraph have the same
case written for them. What makes a run of the agent one Dory workflow is
its run_config (dory_run): dory_openai_agents.RunConfig, the SDK's
RunConfig with the business database's engine, the three tools named as db
tools and the request's ID as the workflow's. Nothing else in the program
knows Dory, and it makes no Dory runtime: in such a run the tools' sessions
are in Dory's transaction, their own transactions savepoints in it. Without
that argument the same program runs on the SDK alone, each tool committing
by itself. In Dory's terms each model call is a compute step and each tool
call a db step. Dory finds each step's parents itself: the steps that wrote
the conversation items it reads.

The agent calls a chat model over any OpenAI-compatible API. With neither
DORY_LLM_BASE_URL nor an API key set, the script starts a fake model server
in this process (dory.FakeLLMServer): the same HTTP calls, a model's
latency, and the answers of refund_model.py (read the order and the
customer's refunds, refund the order's 40000 within the 50000 cap, report
the amount).

Needs the dory and dory-openai-agents packages: pip install -e dory-core -e
dory-openai-agents. It runs on the PostgreSQL database refund_demo, reached
as psql reaches it (PGHOST, PGPORT, PGUSER, PGPASSWORD); DORY_DATABASE_URL
names another database. README.md in this directory runs it step by step
and with a real model; DORY_LOG_LEVEL=DEBUG shows what Dory does.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any

import dory
import dory_openai_agents
import refund_model
from agents import (
    Agent,
    Model,
    OpenAIChatCompletionsModel,
    RunContextWrapper,
    Runner,
    function_tool,
    set_tracing_disabled,
)
from openai import AsyncOpenAI
from pydantic import BaseModel
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import sessionmaker

CAP_CENTS = 50_000
# The business database: by default refund_demo, on the server and as the user
# that PGHOST, PGPORT, PGUSER and PGPASSWORD (or ~/.pgpass) give, as for psql.
DSN = os.environ.get("DORY_DATABASE_URL", "postgresql+psycopg:///refund_demo")
LOG_LEVEL = os.environ.get("DORY_LOG_LEVEL", "INFO")  # DEBUG shows what each attempt does

# The model: an OpenAI-compatible chat completions API.
LLM_BASE_URL = os.environ.get("DORY_LLM_BASE_URL")  # unset: OpenAI, or the fake server
LLM_API_KEY = os.environ.get("DORY_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
LLM_MODEL = os.environ.get("DORY_LLM_MODEL", "gpt-5.4-mini")
FAKE_LLM_LATENCY = os.environ.get("DORY_FAKE_LLM_LATENCY", "0.5,1.5")  # seconds, low,high

# The prompt is the agent's instructions, so it is part of every model call's
# input: a change to it changes what Dory compares.
INSTRUCTIONS = (
    "You are a refund agent. Read the order and the customer's refunds so far, then "
    f"refund the order's amount, lowered so that the customer's refunds stay within {CAP_CENTS} "
    "cents. Answer with the amount you refunded."
)


class Refund(BaseModel):
    """The agent's answer: what it refunded."""

    amount_cents: int


@dataclass
class RefundRequest:
    """One request, as the caller made it: the run's context. Its ID is the
    key the refund is recorded under."""

    request_id: str


def build(model: Model, engine: Engine) -> Agent[RefundRequest]:
    """The agent: the model reads, decides and refunds with three tools,
    each a transaction of its own on the business database."""
    Session = sessionmaker(engine)

    @function_tool
    def read_order(order_id: str) -> dict[str, Any]:
        """The order's customer and its amount in cents."""
        with Session.begin() as session:
            row = session.execute(
                text("SELECT customer_id, amount_cents FROM orders WHERE id = :id"), {"id": order_id}
            ).one()
            return row._asdict()

    @function_tool
    def read_refund_total(customer_id: str) -> int:
        """The customer's refunds so far, in cents."""
        with Session.begin() as session:
            total = session.execute(
                text("SELECT COALESCE(SUM(amount_cents), 0) FROM refunds WHERE customer_id = :c"),
                {"c": customer_id},
            )
            return int(total.scalar_one())

    # The cap is a business rule: the code enforces it, whatever amount the
    # model asked for.
    @function_tool
    def create_refund(
        request: RunContextWrapper[RefundRequest], customer_id: str, amount_cents: int
    ) -> dict[str, int]:
        """Refund the customer this amount in cents, lowered if their refunds
        would pass the cap. Returns the amount refunded."""
        with Session.begin() as session:
            total = session.execute(
                text("SELECT COALESCE(SUM(amount_cents), 0) FROM refunds WHERE customer_id = :c"),
                {"c": customer_id},
            ).scalar_one()
            amount = max(0, min(amount_cents, CAP_CENTS - int(total)))
            session.execute(
                text("INSERT INTO refunds (request_id, customer_id, amount_cents) VALUES (:r, :c, :a)"),
                {"r": request.context.request_id, "c": customer_id, "a": amount},
            )
        return {"amount_cents": amount}

    return Agent(
        name="refund_agent",
        instructions=INSTRUCTIONS,
        model=model,
        tools=[read_order, read_refund_total, create_refund],
        output_type=Refund,
    )


def dory_run(
    agent: Agent[RefundRequest], engine: Engine, request: RefundRequest, tenant_id: str = "shop"
) -> dory_openai_agents.RunConfig:
    """What makes a run of the agent a Dory workflow: its run_config, the
    one place that knows Dory. The agent's three tools use only the business
    database, so they are db tools, and the run's workflow ID is its
    request's ID: the same request again returns the committed outcome and
    refunds nothing. Dory's own tables (dory_meta) are made at the first
    run."""
    return dory_openai_agents.RunConfig(
        engine=engine,
        db_tools=agent.tools,
        workflow_id=request.request_id,
        dory_settings={
            "tenant_id": tenant_id,
            "max_attempts": 3,
            # Every model call is retried this way unless the agent's model
            # settings say otherwise; each try counts against Dory's step budget.
            "compute_retry": {"max_attempts": 3, "interval_seconds": 1.0},
        },
    )


def chat_model() -> Model:
    """The model the agent calls. Retries are left to Dory (compute_retry
    above), so the client itself does not retry."""
    base_url, api_key = LLM_BASE_URL, LLM_API_KEY
    if base_url is None and api_key is None:
        low, high = (float(s) for s in FAKE_LLM_LATENCY.split(","))
        server = dory.FakeLLMServer(refund_model.answer, latency_seconds=(low, high)).start()
        base_url, api_key = server.base_url, "fake"
        set_tracing_disabled(True)  # the SDK's traces go to OpenAI: not from the fake model
    client = AsyncOpenAI(base_url=base_url, api_key=api_key or "unused", timeout=60, max_retries=0)
    return OpenAIChatCompletionsModel(model=LLM_MODEL, openai_client=client)


def create_schema(engine: Engine) -> None:
    """Create the tables and the order once. A second run keeps the refunds,
    so it shows that the same request returns the recorded outcome."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY,"
                " customer_id TEXT NOT NULL, amount_cents INTEGER NOT NULL)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS refunds (request_id TEXT PRIMARY KEY,"
                " customer_id TEXT NOT NULL, amount_cents INTEGER NOT NULL)"
            )
        )
        conn.execute(text("INSERT INTO orders VALUES ('o-42', 'c-17', 40000) ON CONFLICT DO NOTHING"))


if __name__ == "__main__":
    logging.basicConfig(format="%(message)s")
    logging.getLogger("dory").setLevel(LOG_LEVEL)
    engine = create_engine(DSN)
    create_schema(engine)
    agent = build(chat_model(), engine)
    request = RefundRequest(request_id="refund-0001")
    result = Runner.run_sync(
        agent,
        "Refund order o-42 of customer c-17.",
        context=request,
        run_config=dory_run(agent, engine, request),  # without this argument the program runs on the SDK alone
    )
    print({"amount_cents": result.final_output.amount_cents})
    dory_openai_agents.close()
    engine.dispose()
