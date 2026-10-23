"""The refund agent of design §5: an ordinary DBOS application with Dory on.

Compared with a plain DBOS application, three things differ:
DBOSConfig["dory"], @DBOS.workflow(dory=True) on the agent, and dory=True on
the model steps. Database access is DBOS's own @ds.transaction() with
ds.sql_session(). In Dory's terms each @ds.transaction() call is a db step
and each model step a compute step.

The two model steps call a chat model through LangChain's ChatOpenAI, over
any OpenAI-compatible API. With neither DORY_LLM_BASE_URL nor an API key
set, the script starts a fake model server in this process
(dory.FakeLLMServer): the same HTTP calls, a model's latency, and the
answers of refund_model.py (propose the order's 40000, then lower it to keep
the customer's refunds within the 50000 cap).

Needs the DBOS with Dory in this directory, the dory package and
LangChain's OpenAI client: pip install -e dory-core -e dory-dbos
langchain-openai. It runs on PostgreSQL: the business database refund_demo
and DBOS's system database refund_demo_dbos_sys, reached as psql reaches
them (PGHOST, PGPORT, PGUSER, PGPASSWORD); DORY_DATABASE_URL and
DORY_SYSTEM_DATABASE_URL name others. README.md in this directory runs it
step by step and with a real model; DORY_LOG_LEVEL=DEBUG shows what Dory
does.
"""

from __future__ import annotations

import json
import os
from typing import Any

import refund_model
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource, dory
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from sqlalchemy import text

CAP_CENTS = 50_000
# DBOS's system database and the business database: by default
# refund_demo_dbos_sys and refund_demo, on the server and as the user that
# PGHOST, PGPORT, PGUSER and PGPASSWORD (or ~/.pgpass) give, as for psql.
SYS_DB = os.environ.get("DORY_SYSTEM_DATABASE_URL", "postgresql+psycopg:///refund_demo_dbos_sys")
DSN = os.environ.get("DORY_DATABASE_URL", "postgresql+psycopg:///refund_demo")
LOG_LEVEL = os.environ.get("DORY_LOG_LEVEL", "INFO")  # DEBUG shows what each attempt does

# The model: an OpenAI-compatible chat completions API.
LLM_BASE_URL = os.environ.get("DORY_LLM_BASE_URL")  # unset: OpenAI, or the fake server
LLM_API_KEY = os.environ.get("DORY_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
LLM_MODEL = os.environ.get("DORY_LLM_MODEL", "gpt-5.4-mini")
FAKE_LLM_LATENCY = os.environ.get("DORY_FAKE_LLM_LATENCY", "0.5,1.5")  # seconds, low,high

DBOS(
    config={
        "name": "refund-agent",
        "system_database_url": SYS_DB,
        "log_level": LOG_LEVEL,
        "dory": {"database_url": DSN, "tenant_id": "shop", "max_attempts": 3},
    }
)
ds = SQLAlchemyDatasource.create(DSN)


def chat_model() -> ChatOpenAI:
    """The chat model the steps call. Retries are left to the steps'
    @DBOS.step options, so each try counts against Dory's step budget."""
    base_url, api_key = LLM_BASE_URL, LLM_API_KEY
    if base_url is None and api_key is None:
        low, high = (float(s) for s in FAKE_LLM_LATENCY.split(","))
        server = dory.FakeLLMServer(refund_model.answer, latency_seconds=(low, high)).start()
        base_url, api_key = server.base_url, "fake"
    return ChatOpenAI(
        model=LLM_MODEL, base_url=base_url, api_key=api_key or "unused", timeout=60, max_retries=0
    )


LLM = chat_model()


def parse_amount(content: Any, most: int) -> dict[str, int]:
    """The model's reply as {"amount_cents": n} with 0 <= n <= most. Any other
    reply raises, and the step tries again."""
    reply = str(content).strip().removeprefix("```json").removesuffix("```").strip()
    amount = json.loads(reply).get("amount_cents")
    if not isinstance(amount, int) or isinstance(amount, bool) or not 0 <= amount <= most:
        raise ValueError(f"the model answered {content!r}")
    return {"amount_cents": amount}


@ds.transaction()
def read_order(order_id: str) -> dict[str, Any]:
    row = ds.sql_session().execute(
        text("SELECT customer_id, amount_cents FROM orders WHERE id = :id"),
        {"id": order_id},
    ).one()
    return row._asdict()


# A model step takes everything its answer depends on as arguments, the
# model included. Its prompt is in its code, so the version Dory gives it
# changes when the prompt changes.
@DBOS.step(dory=True, retries_allowed=True, max_attempts=3, interval_seconds=1.0)
def propose_refund(llm: BaseChatModel, order: dict[str, Any]) -> dict[str, Any]:
    reply = llm.invoke(
        [
            SystemMessage(
                "You are a refund agent. Propose a refund for the order. "
                'Reply with JSON only: {"amount_cents": <integer>}.'
            ),
            HumanMessage(json.dumps({"order": order}, sort_keys=True)),
        ]
    )
    return parse_amount(reply.content, order["amount_cents"])


@ds.transaction()
def create_refund(workflow_id: str, customer_id: str, amount_cents: int) -> None:
    ds.sql_session().execute(
        text(
            "INSERT INTO refunds (workflow_id, customer_id, amount_cents)"
            " VALUES (:w, :c, :a)"
        ),
        {"w": workflow_id, "c": customer_id, "a": amount_cents},
    )


@ds.transaction()
def read_refund_total(customer_id: str) -> int:
    return int(
        ds.sql_session()
        .execute(
            text(
                "SELECT COALESCE(SUM(amount_cents), 0) FROM refunds"
                " WHERE customer_id = :c"
            ),
            {"c": customer_id},
        )
        .scalar_one()
    )


@DBOS.step(dory=True, retries_allowed=True, max_attempts=3, interval_seconds=1.0)
def review_refund(
    llm: BaseChatModel, proposal: dict[str, Any], total_cents: int, cap_cents: int
) -> dict[str, Any]:
    reply = llm.invoke(
        [
            SystemMessage(
                "You review a proposed refund. The customer's refunds, this one "
                "included, must stay within the cap; lower the amount if they "
                'do not. Reply with JSON only: {"amount_cents": <integer>}.'
            ),
            HumanMessage(
                json.dumps(
                    {"proposal": proposal, "refunds_total_cents": total_cents, "cap_cents": cap_cents},
                    sort_keys=True,
                )
            ),
        ]
    )
    return parse_amount(reply.content, proposal["amount_cents"])


@ds.transaction()
def adjust_refund(workflow_id: str, amount_cents: int) -> None:
    ds.sql_session().execute(
        text("UPDATE refunds SET amount_cents = :a WHERE workflow_id = :w"),
        {"a": amount_cents, "w": workflow_id},
    )


@DBOS.workflow(dory=True)
def refund_agent(customer_id: str, order_id: str) -> dict[str, Any]:
    wid = DBOS.workflow_id
    assert wid is not None
    order = read_order(order_id)  # step 0, db step
    proposal = propose_refund(LLM, order)  # step 1, compute step
    create_refund(wid, customer_id, proposal["amount_cents"])  # step 2, db step, write
    total = read_refund_total(customer_id)  # step 3, db step
    decision = review_refund(LLM, proposal, total, CAP_CENTS)  # step 4, compute step
    # The cap is a business rule: the code enforces it, whatever the model said.
    allowed = max(0, CAP_CENTS - (total - proposal["amount_cents"]))
    amount = min(decision["amount_cents"], allowed)
    if amount != proposal["amount_cents"]:
        adjust_refund(wid, amount)  # step 5, db step, write
    return {"amount_cents": amount}


def create_schema() -> None:
    """Create the tables and the order once. A second run keeps the refunds,
    so it shows that the workflow ID returns the recorded outcome."""
    with ds.engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY,"
                " customer_id TEXT NOT NULL, amount_cents INTEGER NOT NULL)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS refunds (workflow_id TEXT PRIMARY KEY,"
                " customer_id TEXT NOT NULL, amount_cents INTEGER NOT NULL)"
            )
        )
        conn.execute(
            text("INSERT INTO orders VALUES ('o-42', 'c-17', 40000) ON CONFLICT DO NOTHING")
        )


if __name__ == "__main__":
    DBOS.launch()
    create_schema()
    with SetWorkflowID("refund-0001"):
        print(refund_agent("c-17", "o-42"))
    DBOS.destroy()
