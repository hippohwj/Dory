"""The refund agent of design §5: an ordinary DBOS application with Dory on.

Compared with a plain DBOS application, three things differ:
DBOSConfig["dory"], @DBOS.workflow(dory=True) on the agent, and dory=True on
its steps (the two model steps and apply_cap). Database access is DBOS's own
@ds.transaction() with ds.sql_session(). In Dory's terms each
@ds.transaction() call is a db step and each @DBOS.step(dory=True) call a
compute step. Dory finds each step call's parents itself, from where its
arguments came from; apply_cap is a step so that the amount it computes
carries the lineage too.

The two model steps call a chat model through the OpenAI Python client, over
any OpenAI-compatible API. With neither DORY_LLM_BASE_URL nor an API key
set, the script starts a fake model server in this process (refund_model.py,
on dory.FakeLLMServer): the same HTTP calls, a model's latency, and scripted
answers (propose the order's 40000, then lower it to keep the customer's
refunds within the 50000 cap).

Needs the DBOS with Dory in this directory, the dory package and the OpenAI
client: pip install -e dory-core -e dory-dbos openai. It runs on PostgreSQL:
the business database refund_demo and DBOS's system database
refund_demo_dbos_sys, reached as psql reaches them (PGHOST, PGPORT, PGUSER,
PGPASSWORD); DORY_DATABASE_URL and DORY_SYSTEM_DATABASE_URL name others.
README.md in this directory runs it step by step and with a real model;
DORY_LOG_LEVEL=DEBUG shows what Dory does.
"""

from __future__ import annotations

import json
import os
from typing import Any

import refund_model
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from openai import OpenAI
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
        "dory": {
            "database_url": DSN,
            "tenant_id": "shop",
            "max_attempts": 3,
            # Every compute step is retried this way unless it says otherwise;
            # each try counts against Dory's step budget.
            "compute_retry": {"max_attempts": 3, "interval_seconds": 1.0},
        },
    }
)
ds = SQLAlchemyDatasource.create(DSN)


def chat_client() -> OpenAI:
    """The client the model steps call. Retries are left to Dory
    (compute_retry above), so the client itself does not retry."""
    base_url, api_key = LLM_BASE_URL, LLM_API_KEY
    if base_url is None and api_key is None:
        low, high = (float(s) for s in FAKE_LLM_LATENCY.split(","))
        base_url, api_key = refund_model.fake_server((low, high)).base_url, "fake"
    return OpenAI(base_url=base_url, api_key=api_key or "unused", timeout=60, max_retries=0)


LLM = chat_client()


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


# dory=True makes a step a compute step: its answer depends only on its
# arguments, so validate takes the recorded answer instead of asking again.
# A Dory workflow refuses a step without it. The step takes everything its
# answer depends on as arguments, the model's name included; its prompt is
# in its code, so the version Dory gives it changes when the prompt changes.
@DBOS.step(dory=True)
def propose_refund(model: str, order: dict[str, Any]) -> dict[str, Any]:
    reply = LLM.chat.completions.create(
        model=model,
        messages=[
            {
                "role": "system",
                "content": "You are a refund agent. Propose a refund for the order. "
                'Reply with JSON only: {"amount_cents": <integer>}.',
            },
            {"role": "user", "content": json.dumps({"order": order}, sort_keys=True)},
        ],
    )
    return parse_amount(reply.choices[0].message.content, order["amount_cents"])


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


@DBOS.step(dory=True)
def review_refund(
    model: str, proposal: dict[str, Any], total_cents: int, cap_cents: int
) -> dict[str, Any]:
    reply = LLM.chat.completions.create(
        model=model,
        messages=[
            {
                "role": "system",
                "content": "You review a proposed refund. The customer's refunds, this one "
                "included, must stay within the cap; lower the amount if they "
                'do not. Reply with JSON only: {"amount_cents": <integer>}.',
            },
            {
                "role": "user",
                "content": json.dumps(
                    {"proposal": proposal, "refunds_total_cents": total_cents, "cap_cents": cap_cents},
                    sort_keys=True,
                ),
            },
        ],
    )
    return parse_amount(reply.choices[0].message.content, proposal["amount_cents"])


@ds.transaction()
def adjust_refund(workflow_id: str, amount_cents: int) -> None:
    ds.sql_session().execute(
        text("UPDATE refunds SET amount_cents = :a WHERE workflow_id = :w"),
        {"a": amount_cents, "w": workflow_id},
    )


# The cap is a business rule: the code enforces it, whatever the model said.
# As a step, its result comes from it, and the steps its arguments came from
# are its parents, so adjust_refund follows them through it.
@DBOS.step(dory=True)
def apply_cap(
    proposal: dict[str, Any], total_cents: int, decision: dict[str, Any], cap_cents: int
) -> int:
    allowed = max(0, cap_cents - (total_cents - proposal["amount_cents"]))
    return min(decision["amount_cents"], allowed)


# The agent: a plain DBOS workflow with dory=True. Its writes commit
# together, in one transaction, or not at all. When validate finds that
# what it read has changed, Dory repairs it and validates again, and after
# max_validations it starts a new attempt from prepare (max_attempts).
@DBOS.workflow(dory=True)
def refund_agent(customer_id: str, order_id: str) -> dict[str, Any]:
    wid = DBOS.workflow_id
    assert wid is not None
    # Dory records which step each result came from: the results a call gets
    # give it its parents, and a db step also has the db step before it. When
    # validate finds a deviation, repair runs again only the steps it affects.
    order = read_order(order_id)  # step 0, db step
    proposal = propose_refund(LLM_MODEL, order)  # step 1, compute step
    create_refund(wid, customer_id, proposal["amount_cents"])  # step 2, db step, write
    total = read_refund_total(customer_id)  # step 3, db step
    decision = review_refund(LLM_MODEL, proposal, total, CAP_CENTS)  # step 4, compute step
    amount = apply_cap(proposal, total, decision, CAP_CENTS)  # step 5, compute step
    # Code outside steps runs again whenever prepare or repair runs the
    # function, which repair does from the top.
    if amount != proposal["amount_cents"]:
        adjust_refund(wid, amount)  # step 6, db step, write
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
