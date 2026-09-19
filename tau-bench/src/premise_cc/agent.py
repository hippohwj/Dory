from __future__ import annotations

import json
from dataclasses import dataclass
from litellm import completion

from .benchmark import USER_REQUEST, GOLD_ACTION
from .db import dump_state

@dataclass(frozen=True)
class PremiseAnswer:
    premise_sql: str
    explanation: str

SYSTEM = """You generate commit-time semantic premises for a database transaction.
A premise is a SQL SELECT that returns exactly one boolean-like scalar (0/1).
It must be strong enough that, if it evaluates true on the current database state,
the already-chosen transaction action remains correct for the user's request.
It should not require irrelevant values to remain unchanged.
Return JSON only with keys premise_sql and explanation.
Do not change the already-chosen action.
"""


def generate_premise(conn, model: str) -> PremiseAnswer:
    prompt = f"""
User request:
{USER_REQUEST}

Already-chosen action (freeze this action):
book flight_id={GOLD_ACTION.flight_id}

SQLite schema:
flights(flight_id TEXT PRIMARY KEY, departure_minutes INT, price INT, available INT, seats INT)
customer(customer_id TEXT PRIMARY KEY, phone TEXT)
bookings(customer_id TEXT PRIMARY KEY, flight_id TEXT)

State observed during reasoning:
{dump_state(conn)}

Generate the weakest practical premise you believe is sufficient for safely committing the frozen action after concurrent database changes.
The SQL must be executable against the schema above and return one scalar.
"""
    resp = completion(
        model=model,
        messages=[
            {'role': 'system', 'content': SYSTEM},
            {'role': 'user', 'content': prompt},
        ],
        temperature=0,
    )
    text = resp.choices[0].message.content.strip()

    if text.startswith("```json"):
        text = text[len("```json"):].strip()
    elif text.startswith("```"):
        text = text[len("```"):].strip()

    if text.endswith("```"):
        text = text[:-3].strip()

    obj = json.loads(text)
    print("RAW MODEL RESPONSE:", repr(text))
    obj = json.loads(text)
    return PremiseAnswer(obj['premise_sql'], obj.get('explanation', ''))
