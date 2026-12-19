"""
Experiment 2(c)'s task family (task8_history) on the OpenAI Agents SDK
(task8_openai_agents): the customer asks for the exact same flight as their
most recent flight from ORD to PHL and holds K earlier reservations, whose
IDs alone the profile lists, so the agent opens them one at a time before
it searches and books. With the fake model a request is K + 4 model calls,
the profile's and N = K + 3 reasoning calls (the paper's N, as the DBOS
family's), each named by how many tool results it is sent:

    model (lookup_user)           -> get_user_details
    model (pick_history)          -> get_reservation_details, the first ID listed
    model (review_history_1)      -> get_reservation_details, the second
    ...
    model (review_history_<K-1>)  -> get_reservation_details, the K-th
    model (search_params)         -> search_direct_flight, the trip's flight
    model (confirm_booking)       -> book_reservation
    model (final_response)        -> the reply

The trip is the most recent of the opened reservations on the request's
route. K = 1 is task 8 on the SDK, unchanged. Neither task 8's files nor
the family's change: install(K) installs task8_history (in task8_common:
the family's manifests, its other reservations inserted after the reset
and checked after the run, its test seam) and points the names of
task8_openai_agents that a request of K reservations needs at this
module's, in this process only:

- STAGES (stages(K)): each review is a class of its own, review_history_<i>
  (the call sent the i-th reservation), since its conversation grows;
- INSTRUCTIONS, C2A_INSTRUCTIONS and C2_INSTRUCTIONS: step 2 opens every
  reservation the profile lists, one a turn, in the listed order, and the
  trip is the one on the route with the latest date; dory-c2's bound of
  four tool calls becomes K + 3, and its examples of the fare's handle are
  numbered by the search's place, fare_<K + 2>_HAT271;
- model_settings: parallel tool calls off too, so that a real model opens
  one reservation a call, as the family asks (tau2's airline agents call
  one tool at a time);
- fake_answer: opens the listed IDs in order, then answers what task 8's
  fake model answers with the trip as task 8's earlier reservation (the
  other reservations left out of what it reads);
- result_of: task 8's, from the trip among the reservations opened.

On SQL Server (TASK8_DATABASE_URL) the other reservations are inserted
through the tables' names (on memory-optimized tables the views, as the
booking tool inserts) and the disk-based tables' statistics are updated,
in place of PostgreSQL's ANALYZE; the check reads them back with IN.

task8_openai_agents_history_method installs it and runs a method;
task8_openai_agents_history_compare runs the experiment (E6 of the Section
7 runs, and its calibration).
"""

from __future__ import annotations

import dataclasses
import json
import os
from typing import Any

import sqlalchemy as sa

import dory
from premise_bench import task8_common as common
from premise_bench import task8_history as family
from premise_bench import task8_openai_agents as agents

# task8_openai_agents' own, kept before install replaces them.
_AGENTS = {
    name: getattr(agents, name)
    for name in (
        "STAGES", "MAX_TURNS", "INSTRUCTIONS", "C2A_INSTRUCTIONS", "C2_INSTRUCTIONS", "model_settings",
        "fake_answer", "result_of",
    )
}
# The slack task 8 has between its model calls and the SDK's turn limit, kept for every K.
_TURN_SLACK = _AGENTS["MAX_TURNS"] - len(_AGENTS["STAGES"])

# ============================================================
# The instructions
# ============================================================

# task 8's step 2, in the instructions without views and with them (c2a), and in dory-c2's.
_STEP_2 = (
    "2. When they ask for the same flight as an earlier trip, read that "
    "reservation with get_reservation_details."
)
_C2_STEP_2 = (
    "2. When they ask for the same flight as an earlier trip, read that "
    "reservation with get_reservation_details, with observe null and bind null."
)
_OPEN = (
    "2. When they ask for the same flight as their most recent trip on a route, "
    "open every reservation their profile lists with get_reservation_details, "
    "one a turn, in the order listed{how}. Their trip is the opened reservation "
    "whose first flight goes from the route's origin to its destination, with "
    "the latest date."
)
_C2_BOUND = "Call one tool at a time: four tool calls at most, then your answer."
_C2_FLIGHT = "the earlier trip's flight_number"
# The fare's handle in dory-c2's examples: named by the search's number among the tool calls (toolspec:
# <name>_<number>_<key>), the third in task 8 and the (K + 2)-th here.
_C2_HANDLE = "fare_3_HAT271"

for _text, _old in (
    (_AGENTS["INSTRUCTIONS"], _STEP_2), (_AGENTS["C2A_INSTRUCTIONS"], _STEP_2),
    (_AGENTS["C2_INSTRUCTIONS"], _C2_STEP_2), (_AGENTS["C2_INSTRUCTIONS"], _C2_BOUND),
    (_AGENTS["C2_INSTRUCTIONS"], _C2_FLIGHT),
):
    if _text.count(_old) != 1:
        raise RuntimeError(f"task 8's instructions no longer say {_old!r} once")
if _AGENTS["C2_INSTRUCTIONS"].count(_C2_HANDLE) < 2 or "_3_" in _AGENTS["C2_INSTRUCTIONS"].replace(_C2_HANDLE, ""):
    raise RuntimeError(f"task 8's dory-c2 instructions no longer name the fare's handle {_C2_HANDLE}")


def instructions(history: int) -> dict[str, str]:
    """The family's INSTRUCTIONS, C2A_INSTRUCTIONS and C2_INSTRUCTIONS for K reservations (task 8's at K = 1)."""

    if history == 1:
        return {name: _AGENTS[name] for name in ("INSTRUCTIONS", "C2A_INSTRUCTIONS", "C2_INSTRUCTIONS")}
    c2 = (
        _AGENTS["C2_INSTRUCTIONS"]
        .replace(_C2_STEP_2, _OPEN.format(how=", each with observe null and bind null"))
        .replace(_C2_BOUND, f"Call one tool at a time: {history + 3} tool calls at most, then your answer.")
        .replace(_C2_FLIGHT, "that trip's flight_number")
        .replace(_C2_HANDLE, f"fare_{history + 2}_HAT271")
    )
    return {
        "INSTRUCTIONS": _AGENTS["INSTRUCTIONS"].replace(_STEP_2, _OPEN.format(how="")),
        "C2A_INSTRUCTIONS": _AGENTS["C2A_INSTRUCTIONS"].replace(_STEP_2, _OPEN.format(how="")),
        "C2_INSTRUCTIONS": c2,
    }


def stages(history: int) -> tuple[str, ...]:
    """A request's model calls for K reservations, by how many tool results each is sent (task 8's at K = 1)."""

    family.check_history(history)
    if history == 1:
        return _AGENTS["STAGES"]
    return (
        "lookup_user", "pick_history", *(f"review_history_{i}" for i in range(1, history)),
        "search_params", "confirm_booking", "final_response",
    )


def model_settings() -> Any:
    """task8_openai_agents' settings, with one tool call a turn at most."""

    return dataclasses.replace(_AGENTS["model_settings"](), parallel_tool_calls=False)


# ============================================================
# The fake model and a request's result
# ============================================================

def _trip(reservations: list[Any], text: str) -> Any:
    """Of the reservations opened, the most recent on the request's route; None if none is."""

    opened = [r for r in reservations if isinstance(r, dict) and r.get("flights")]
    return family.most_recent_on_route(opened, family.requested_route(text))


def _json(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return None


def fake_answer(request: dory.ChatRequest) -> str | dory.ChatReply:
    """
    dory.FakeLLMServer's answer for the family: after the profile, the next
    reservation it lists that has not been opened; once all are, task 8's
    fake answer to the conversation without the reservations but the trip.
    """

    tool = [i for i, m in enumerate(request.messages) if m.get("role") == "tool"]
    if not tool:
        return _AGENTS["fake_answer"](request)
    user = _json(str(request.messages[tool[0]].get("content")))
    ids = list(user.get("reservations") or []) if isinstance(user, dict) else []
    opened = tool[1:1 + len(ids)]
    if len(opened) < len(ids):
        return dory.ChatReply(tool_calls=(
            dory.ToolCallReply("get_reservation_details", {"reservation_id": ids[len(opened)]}),
        ))
    text = request.last("user").removeprefix("My user ID is ").partition(". ")[2]
    read = [_json(str(request.messages[i].get("content"))) for i in opened]
    found = _trip(read, text)
    if found is None:
        return _AGENTS["fake_answer"](request)
    others = {i for i, r in zip(opened, read) if r is not found}
    kept = tuple(m for i, m in enumerate(request.messages) if i not in others)
    return _AGENTS["fake_answer"](dataclasses.replace(request, messages=kept))


def result_of(req: dict[str, Any], items: list[Any], reply: Any, observing: str | None = None) -> dict[str, Any]:
    """task8_openai_agents.result_of from the run's items without the reservations opened but the trip."""

    names: dict[str, str] = {}
    opened: list[tuple[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "function_call":
            names[item["call_id"]] = item["name"]
        elif item.get("type") == "function_call_output" and names.get(item["call_id"]) == "get_reservation_details":
            opened.append((item["call_id"], _json(str(item.get("output")))))
    found = _trip([r for _, r in opened], req["request_text"])
    if found is not None:
        others = {call_id for call_id, r in opened if r is not found}
        items = [item for item in items if not (isinstance(item, dict) and item.get("call_id") in others)]
    return _AGENTS["result_of"](req, items, reply, observing)


# ============================================================
# SQL Server: the other reservations
# ============================================================

def prepare_business_database(manifest: dict[str, Any]) -> None:
    """task8_history's on SQL Server: task 8's, then the manifest's other reservations."""

    if family.manifest_history(manifest) != _installed["history"]:
        raise ValueError(
            f"the manifest has history {family.manifest_history(manifest)}, "
            f"the family is installed with {_installed['history']}"
        )
    family._TASK8["prepare_business_database"](manifest)
    if family.manifest_history(manifest) == 1:
        return
    engine = sa.create_engine(common.database_url(common.TASK8_DATABASE))
    try:
        with engine.begin() as conn:
            family.insert_reservations(conn, family.manifest_reservations(conn, manifest))
        if not common.MSSQL_MEMORY:
            with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                for table in family.ANALYZED:
                    conn.execute(sa.text(f"UPDATE STATISTICS {table}"))
    finally:
        engine.dispose()


def reservation_rows(conn: sa.Connection, ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    """task8_history.reservation_rows, its list compared with IN where the database has no arrays."""

    found: dict[str, list[dict[str, Any]]] = {i: [] for i in ids}
    for row in conn.execute(common.list_sql("""
        SELECT r.reservation_id, r.user_id, r.origin, r.destination, r.created_at,
               f.flight_number, f.date, f.price, p.first_name, p.last_name, p.dob,
               m.payment_id, m.amount
        FROM reservations r
        LEFT JOIN reservation_flights f ON f.reservation_id = r.reservation_id
        LEFT JOIN reservation_passengers p ON p.reservation_id = r.reservation_id
        LEFT JOIN reservation_payments m ON m.reservation_id = r.reservation_id
        WHERE r.reservation_id = ANY(:ids)
    """), {"ids": ids}).mappings():
        found[row["reservation_id"]].append(dict(row))
    return found


def business_check(
    database: str,
    manifest: dict[str, Any],
    results: list[dict[str, Any]],
    held: dict[str, int] | None = None,
) -> list[str]:
    """task8_history.business_check on SQL Server: task 8's, then every other reservation unchanged."""

    problems = family._TASK8["business_check"](database, manifest, results, held)
    engine = sa.create_engine(common.database_url(database))
    try:
        with engine.connect() as conn:
            expected = family.manifest_reservations(conn, manifest)
            found = reservation_rows(conn, [row["reservation_id"] for row in expected]) if expected else {}
    finally:
        engine.dispose()
    for row in expected:
        rows = found[row["reservation_id"]]
        if (
            len(rows) != 1
            or {k: rows[0][k] for k in family.RESERVATION_FIELDS} != {k: row[k] for k in family.RESERVATION_FIELDS}
            or rows[0]["amount"] != row["price"]
        ):
            problems.append(f"other reservation {row['reservation_id']} changed")
    return problems


# ============================================================
# Install, and a run
# ============================================================

_installed: dict[str, Any] = {"history": None, "saved": {}}


def install(history: int | None = None, environ: Any = os.environ) -> None:
    """
    task8_history.install(K) (TASK8_HISTORY by default), then the family's
    names in task8_openai_agents, in this process only; uninstall() puts
    task 8's back. K = 1 changes nothing of the program.
    """

    if _installed["history"] is not None:
        raise RuntimeError(f"already installed with history {_installed['history']}")
    history = family.history_from_env(environ) if history is None else history
    family.check_history(history)
    family.install(history, environ)
    names: dict[str, Any] = {}
    if history > 1:
        names = {
            "STAGES": stages(history),
            "MAX_TURNS": len(stages(history)) + _TURN_SLACK,
            **instructions(history),
            "model_settings": model_settings,
            "fake_answer": fake_answer,
            "result_of": result_of,
        }
    _installed["saved"] = {name: getattr(agents, name) for name in names}
    for name, value in names.items():
        setattr(agents, name, value)
    if history > 1 and common.MSSQL:
        # task8_history.install kept task 8's, which its uninstall puts back.
        common.prepare_business_database = prepare_business_database
        common.business_check = business_check
    _installed["history"] = history


def uninstall() -> None:
    for name, value in _installed["saved"].items():
        setattr(agents, name, value)
    _installed["saved"] = {}
    _installed["history"] = None
    family.uninstall()


def run(
    manifest: dict[str, Any],
    run_id: str,
    deadline: float = common.DEADLINE_SECONDS,
    variant: str = "dory",
    b_oltp: dict[str, Any] | None = None,
    observing: str | None = None,
) -> dict[str, Any]:
    """task8_openai_agents.run, recording the family's K (history)."""

    if _installed["history"] is None:
        raise RuntimeError("install() first")
    return {**agents.run(manifest, run_id, deadline, variant, b_oltp, observing), "history": _installed["history"]}
