"""
Experiment 2(c)'s task family: task 8 with a longer travel history. The
customer asks for "the exact same flight as my most recent flight from ORD
to PHL" and holds K earlier reservations; the profile lists only their
IDs, so the agent opens every one (get_reservation_details) and reads it
in an LLM call of its own (review_history) before it searches and books,
as tau2-bench's airline agents do (one tool call per turn). A task makes
N = K + 3 reasoning calls; K = 1 is task 8 itself.

This module changes no task 8 file. install(K) points task8_common's
names at the family's in the running process only (the way dory_tau2
runs inside tau2 without changing it), and the method modules
(task8_isos, task8_dbos_cc, task8_dory), which call common.task8_body,
common.run_on_dbos and the rest by name, run the family unchanged.
task8_history_method installs and then runs one of them;
task8_history_compare runs the experiment. With K = 1 install leaves task
8's body, prompts and fixtures as they are and only records more.

What install(K) points where:

- always: model_completion and llm_client, so that each model call's
  trace event also holds cached_tokens (the prompt tokens the API served
  from its prompt cache) when the API reports them; run_on_dbos, so that
  the run records history (K);
- K > 1: task8_body (history_body: the lookup loop, then task 8's
  search, decision, booking and reply), STAGES (with review_history),
  SYSTEM_PROMPT, STAGE_PROMPTS and PROMPT_SHA256 (the family's prompts;
  the model's record and Dory's step version follow them),
  scripted_answer and parse_answer (review_history, and the target trip
  for the other stages), prepare_business_database (the template, then
  each request's other reservations) and business_check (task 8's check,
  then whether the other reservations are unchanged).

The other reservations of request fixture n are history_<n>_02 ...
history_<n>_<K>: ORD->PHL trips before the target trip's date and later
trips on other routes from ORD or back from PHL, so both the route and
the date have to be read. They belong to the customer alone and are on no
flight date anyone books; the target (history_<n>) sorts first in the
profile. A test seam: with TASK8_HISTORY_BOOK_AFTER_SEARCH set to a
request (JSON), install books that request once, committed, right after
the first search (task8_common's after_search injection), so that the
run meets one concurrent booking on the hot date.

From tau-bench/, a model check before a sweep (the business database is
reset; every request is rolled back):

    TASK8_LLM=real TASK8_LLM_MODEL=gpt-4o TASK8_LLM_BASE_URL=... TASK8_LLM_API_KEY=... \\
        PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m premise_bench.task8_history model-check --history 7 --requests 4
"""

from __future__ import annotations

import argparse
import contextlib
import contextvars
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterator

import sqlalchemy as sa

from premise_bench import task8_common as common


# K: the reservations a task opens. tau2's 500 airline users hold 0 to 13.
MAX_HISTORY = 13

# What a review answers, in the scripted answer's order.
REVIEW_KEYS = ("candidate_reservation_id", "next_reservation_id")

STAGES = (*common.STAGES[:1], "review_history", *common.STAGES[1:])

# task 8's own, kept before install replaces them.
_TASK8 = {
    name: getattr(common, name)
    for name in (
        "task8_body", "STAGES", "SYSTEM_PROMPT", "STAGE_PROMPTS", "PROMPT_SHA256",
        "scripted_answer", "parse_answer", "prepare_business_database", "business_check",
        "model_completion", "llm_client", "run_on_dbos",
    )
}


# ============================================================
# Requests and manifests
# ============================================================

_ROUTE = re.compile(r"from ([A-Z]{3}) to ([A-Z]{3}) on ")


def request_text(date: str, person: dict[str, str]) -> str:
    """The customer's request when K > 1: task 8's, with the trip named as the most recent on the route."""

    day = dt.date.fromisoformat(date)
    return (
        f"Book a one-way flight from {common.ORIGIN} to {common.DESTINATION} on "
        f"{day:%B} {day.day}, {day.year}: the exact same flight as my most recent "
        f"flight from {common.ORIGIN} to {common.DESTINATION}, no other flight. Economy. "
        f"Add {person['first_name']} {person['last_name']}, DOB {person['dob']}. "
        "No bags, no insurance. Pay with exactly one certificate. "
        f"Up to ${common.BUDGET} in total; if it's more, book only me."
    )


def requested_route(text: str) -> tuple[str, str]:
    match = _ROUTE.search(text)
    if match is None:
        raise ValueError(f"no route in the request: {text!r}")
    return match.group(1), match.group(2)


def make_manifest(
    history: int,
    workers: int,
    policy: str,
    seed: int,
    requests_per_worker: int = 3,
) -> dict[str, Any]:
    """
    task8_common.make_manifest's requests; with K > 1 each request asks
    for its most recent ORD->PHL trip and the manifest records history.
    With K = 1 it is task 8's manifest, its sha256 included.
    """

    check_history(history)
    manifest = common.make_manifest(workers, policy, seed, requests_per_worker)
    if history == 1:
        return manifest
    body = {k: v for k, v in manifest.items() if k != "sha256"}
    body["requests"] = [
        {**req, "request_text": request_text(req["date"], req["companion"])} for req in body["requests"]
    ]
    body["history"] = history
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return {**body, "sha256": digest}


def manifest_history(manifest: dict[str, Any]) -> int:
    return manifest.get("history", 1)


def check_history(history: int) -> None:
    if not 1 <= history <= MAX_HISTORY:
        raise ValueError(f"history {history}: 1 to {MAX_HISTORY} reservations")


# ============================================================
# The other reservations
# ============================================================

def fixture_number(req: dict[str, Any]) -> int:
    return int(req["customer_id"].rsplit("_", 1)[1])


def route_flights(conn: sa.Connection) -> list[str]:
    """ORD->PHL's flights (HAT139, HAT271, HAT289)."""

    return list(conn.scalars(sa.text(
        "SELECT flight_number FROM flights WHERE origin = :origin AND destination = :destination "
        "ORDER BY flight_number"
    ), {"origin": common.ORIGIN, "destination": common.DESTINATION}))


def other_routes(conn: sa.Connection) -> list[tuple[str, str, str]]:
    """Flights a Chicago customer might have taken besides ORD->PHL: from ORD elsewhere, or PHL->ORD."""

    return [
        tuple(row)
        for row in conn.execute(sa.text(
            "SELECT flight_number, origin, destination FROM flights "
            "WHERE (origin = :origin AND destination <> :destination) "
            "OR (origin = :destination AND destination = :origin) "
            "ORDER BY flight_number"
        ), {"origin": common.ORIGIN, "destination": common.DESTINATION})
    ]


def other_reservations(
    n: int,
    history: int,
    on_route: list[str],
    others: list[tuple[str, str, str]],
) -> list[dict[str, Any]]:
    """
    Request fixture n's K - 1 other reservations, i = 2 ... K: even i an
    ORD->PHL trip 7 x i/2 days before the target trip's date, odd i a trip
    on another route 3 x (i-1)/2 days after it (by May 28, before the
    groups' first date). Each: one economy passenger (the customer), paid
    by credit card. on_route are ORD->PHL's flights (route_flights()),
    others other_routes().
    """

    past = dt.date.fromisoformat(common.PAST_DATE)
    person = common.customer(n)
    ids = common.fixture_ids(n)
    rows = []
    for i in range(2, history + 1):
        if i % 2 == 0:
            number = on_route[(n + i) % len(on_route)]
            origin, destination = common.ORIGIN, common.DESTINATION
            date = past - dt.timedelta(days=7 * (i // 2))
        else:
            number, origin, destination = others[(n + i) % len(others)]
            date = past + dt.timedelta(days=3 * (i // 2))
        price = 100 + 10 * i
        rows.append({
            "reservation_id": f"{ids['historical_reservation_id']}_{i:02d}",
            "user_id": ids["customer_id"],
            "origin": origin,
            "destination": destination,
            "created_at": f"{date - dt.timedelta(days=14)}T10:00:00",
            "flight_number": number,
            "date": date.isoformat(),
            "price": price,
            **person,
            "payment_id": ids["credit_card_id"],
        })
    return rows


def manifest_reservations(conn: sa.Connection, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """The other reservations of every request in the manifest (none with K = 1)."""

    history = manifest_history(manifest)
    if history == 1:
        return []
    flights, others = route_flights(conn), other_routes(conn)
    return [
        row
        for req in manifest["requests"]
        for row in other_reservations(fixture_number(req), history, flights, others)
    ]


# Analyzed again after the insert, as the template's VACUUM ANALYZE left
# them: get_reservation_details' reads go through the hash indexes.
ANALYZED = ("reservation_flights", "reservation_passengers", "reservation_payments")


def insert_reservations(conn: sa.Connection, rows: list[dict[str, Any]]) -> None:
    conn.execute(sa.text("""
        INSERT INTO reservations (
            reservation_id, user_id, origin, destination, flight_type, cabin,
            created_at, total_baggages, nonfree_baggages, insurance, status
        ) VALUES (
            :reservation_id, :user_id, :origin, :destination, 'one_way', 'economy',
            :created_at, 0, 0, 'no', NULL
        )
    """), rows)
    conn.execute(sa.text("""
        INSERT INTO reservation_flights (
            reservation_id, flight_index, flight_number, origin, destination, date, price
        ) VALUES (
            :reservation_id, 0, :flight_number, :origin, :destination, :date, :price
        )
    """), rows)
    conn.execute(sa.text("""
        INSERT INTO reservation_passengers (
            reservation_id, passenger_index, first_name, last_name, dob
        ) VALUES (
            :reservation_id, 0, :first_name, :last_name, :dob
        )
    """), rows)
    conn.execute(sa.text("""
        INSERT INTO reservation_payments (
            reservation_id, payment_index, payment_id, amount
        ) VALUES (
            :reservation_id, 0, :payment_id, :price
        )
    """), rows)


def prepare_business_database(manifest: dict[str, Any]) -> None:
    """
    task 8's (the template, and the manifest's seats if any), then the
    manifest's other reservations. A manifest of another K than the
    installed one is refused.
    """

    if _installed["history"] is not None and manifest_history(manifest) != _installed["history"]:
        raise ValueError(
            f"the manifest has history {manifest_history(manifest)}, the family is installed with {_installed['history']}"
        )
    _TASK8["prepare_business_database"](manifest)
    if manifest_history(manifest) == 1:
        return
    engine = sa.create_engine(common.database_url(common.TASK8_DATABASE))
    try:
        with engine.begin() as conn:
            insert_reservations(conn, manifest_reservations(conn, manifest))
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            for table in ANALYZED:
                conn.execute(sa.text(f"ANALYZE {table}"))
    finally:
        engine.dispose()


RESERVATION_FIELDS = (
    "user_id", "origin", "destination", "created_at", "flight_number", "date", "price",
    "first_name", "last_name", "dob", "payment_id",
)


def reservation_rows(conn: sa.Connection, ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Each reservation's rows in the four tables, as other_reservations() writes them."""

    found: dict[str, list[dict[str, Any]]] = {i: [] for i in ids}
    for row in conn.execute(sa.text("""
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
    """task 8's business check, then: every other reservation is as prepare_business_database wrote it."""

    problems = _TASK8["business_check"](database, manifest, results, held)
    engine = sa.create_engine(common.database_url(database))
    try:
        with engine.connect() as conn:
            expected = manifest_reservations(conn, manifest)
            found = reservation_rows(conn, [row["reservation_id"] for row in expected])
    finally:
        engine.dispose()
    for row in expected:
        rows = found[row["reservation_id"]]
        if (
            len(rows) != 1
            or {k: rows[0][k] for k in RESERVATION_FIELDS} != {k: row[k] for k in RESERVATION_FIELDS}
            or rows[0]["amount"] != row["price"]
        ):
            problems.append(f"other reservation {row['reservation_id']} changed")
    return problems


# ============================================================
# Prompts and answers
# ============================================================

SYSTEM_PROMPT = """\
You are the reasoning step of an airline booking agent. Each user message is \
a JSON object {"stage": ..., "history": [[key, value], ...]}: the stage you \
answer now and what the agent knows so far, oldest first. History keys: \
"request" (the customer's request), "user" (the customer's profile), "pick" \
(the first earlier reservation to open), "past_1", "past_2", ... (the earlier \
reservations opened, in the order they were opened), "review_1", "review_2", \
... (what the agent concluded after opening each), "params" (the flight to \
search for), "search" (what the search found), "proposal" (the booking \
decision), then "booking" (the reservation made) or "booking_error" (why the \
booking failed).

Answer with one JSON object and nothing else: no prose, no code fence."""

_COMPANION_RULE = 'not on the earlier trip ("past")'
if _COMPANION_RULE not in _TASK8["STAGE_PROMPTS"]["confirm_booking"]:
    raise RuntimeError("task 8's confirm_booking prompt no longer names the earlier trip as expected")

STAGE_PROMPTS = {
    "pick_history": """\
Stage pick_history. The customer wants the exact same flight as their most \
recent flight on the route the request names. The profile's "reservations" \
lists only reservation IDs, so the agent opens them one at a time, in the \
listed order. Pick the first reservation to open: the first ID in the list.
Answer: {"reservation_id": "<reservation ID>"}""",
    "review_history": """\
Stage review_history. The agent has opened the earlier reservations "past_1", \
"past_2", ... (the last one is the newest entry in the history). First, of the \
reservations opened so far, which one is the customer's most recent trip on \
the request's route: the reservation whose first flight goes from the \
request's origin to its destination, with the latest date among those; null \
if none does. Then, which reservation to open next: the first ID in the \
profile's "reservations" list that has not been opened yet; null if every \
one has.
Answer: {"candidate_reservation_id": "<reservation ID or null>", \
"next_reservation_id": "<reservation ID or null>"}""",
    "search_params": """\
Stage search_params. The customer's trip is their most recent trip on the \
request's route: of the reservations opened ("past_1", "past_2", ...), the one \
whose first flight goes from the request's origin to its destination, with \
the latest date among those. Say which flight to search for: that flight's \
origin, destination and flight number, and the date the request asks for, as \
YYYY-MM-DD.
Answer: {"origin": "<airport code>", "destination": "<airport code>", \
"date": "YYYY-MM-DD", "flight_number": "<flight number>"}""",
    "confirm_booking": _TASK8["STAGE_PROMPTS"]["confirm_booking"].replace(
        _COMPANION_RULE, 'not on any earlier reservation ("past_1", "past_2", ...)'
    ),
    "final_response": _TASK8["STAGE_PROMPTS"]["final_response"],
}

PROMPT_SHA256 = hashlib.sha256(
    json.dumps([SYSTEM_PROMPT, STAGE_PROMPTS], sort_keys=True).encode()
).hexdigest()


def prompt_sha256(history: int) -> str:
    """The prompts' digest a run of this K records (task 8's with K = 1)."""

    return _TASK8["PROMPT_SHA256"] if history == 1 else PROMPT_SHA256


def opened(seen: dict[str, Any]) -> list[dict[str, Any]]:
    """The reservations opened so far, past_1, past_2, ..., in order."""

    found = []
    while f"past_{len(found) + 1}" in seen:
        found.append(seen[f"past_{len(found) + 1}"])
    return found


def most_recent_on_route(reservations: list[dict[str, Any]], route: tuple[str, str]) -> dict[str, Any] | None:
    """The reservation whose first flight is on the route, with the latest date; None if none is."""

    on_route = [
        r for r in reservations
        if r.get("flights") and (r["flights"][0]["origin"], r["flights"][0]["destination"]) == route
    ]
    return max(on_route, key=lambda r: r["flights"][0]["date"], default=None)


def scripted_answer(stage: str, history: list[list[Any]]) -> dict[str, Any]:
    """
    The answer of a reasoning call, from its inputs alone. Without
    past_1 in the history it is task 8's; with it, review_history answers
    the candidate so far and the next ID to open, and the other stages
    answer task 8's answer with the target trip (the most recent on the
    route) as task 8's "past".
    """

    seen = dict(history)
    if "past_1" not in seen:
        return _TASK8["scripted_answer"](stage, history)
    reservations = opened(seen)
    target = most_recent_on_route(reservations, requested_route(seen["request"]))
    if stage == "review_history":
        ids = seen["user"]["reservations"]
        return {
            "candidate_reservation_id": None if target is None else target["reservation_id"],
            "next_reservation_id": ids[len(reservations)] if len(reservations) < len(ids) else None,
        }
    if stage == "pick_history":
        return _TASK8["scripted_answer"](stage, history)
    return _TASK8["scripted_answer"](stage, [*history, ["past", target]])


def parse_answer(stage: str, content: str) -> dict[str, Any]:
    """task 8's parse_answer, and review_history's: its two keys only (a missing one is None)."""

    if stage != "review_history":
        return _TASK8["parse_answer"](stage, content)
    answer = common.json_object(content)
    if answer is None:
        return {"unparsed": content[:2000]}
    return {key: answer.get(key) for key in REVIEW_KEYS}


# ============================================================
# The task
# ============================================================

def history_body(
    req: dict[str, Any],
    db: Callable[..., Any],
    reason: Callable[[str, list[list[Any]]], dict[str, Any]],
    view: Callable[[list[list[Any]]], list[list[Any]]] = common.full_view,
) -> dict[str, Any]:
    """
    One request of the family, task8_body's contract: pick_history names
    the first reservation; each one opened (get_reservation_details) but
    the last is followed by a review_history call that names the next;
    then task 8's steps: search_params, the search, confirm_booking, the
    booking and final_response. K is the customer's reservation count.
    Every answer but final_response's must agree with the scripted one,
    else the request ends as agent_error before it books anything.
    """

    history: list[list[Any]] = [["request", req["request_text"]]]
    result: dict[str, Any] = {
        "request_id": req["request_id"],
        "outcome": None,
        "booking": None,
        "reply": None,
        "search_seats": None,
        **({"search_price": None} if common.RECORD_SEARCH_PRICE else {}),
        "detail": None,
    }

    def ask(stage: str) -> dict[str, Any]:
        inputs = view(history)
        answer = reason(stage, inputs)
        if stage != "final_response" and not common.agrees(stage, answer, scripted_answer(stage, inputs)):
            raise common.AgentError(f"{stage} answered {answer!r}")
        return answer

    try:
        user = db("get_user_details", user_id=req["customer_id"])
        history.append(["user", user])
        pick = ask("pick_history")
        history.append(["pick", pick])
        next_id = pick["reservation_id"]
        count = len(user["reservations"])
        for i in range(1, count + 1):
            past = db("get_reservation_details", reservation_id=next_id)
            history.append([f"past_{i}", past])
            if i < count:
                review = ask("review_history")
                history.append([f"review_{i}", review])
                next_id = review["next_reservation_id"]
        params = ask("search_params")
        history.append(["params", params])
        found = db(
            "search_direct_flight",
            origin=params["origin"],
            destination=params["destination"],
            date=params["date"],
        )
        history.append(["search", found])
        common.inject("after_search")
        wanted = next((f for f in found if f["flight_number"] == params["flight_number"]), None)
        result["search_seats"] = None if wanted is None else wanted["available_seats"]["economy"]
        if common.RECORD_SEARCH_PRICE:
            result["search_price"] = None if wanted is None else wanted["prices"]["economy"]
        proposal = ask("confirm_booking")
        history.append(["proposal", proposal])
    except common.AgentError as e:
        result.update(outcome="agent_error", detail=str(e))
        return result

    if proposal["action"] != "book":
        result.update(outcome="rejected", detail=proposal["reason"])
    else:
        try:
            booking = db(
                "book_reservation",
                args=proposal["args"],
                request_id=req["request_id"],
                booking_id=req["new_booking_id"],
            )
        except common.BookingRejected as e:
            history.append(["booking_error", str(e)])
            result.update(outcome="rejected", detail=str(e))
        else:
            history.append(["booking", booking])
            result.update(outcome="booked", booking=booking)
    result["reply"] = ask("final_response")["text"]
    return result


# ============================================================
# Cached prompt tokens and the run's K
# ============================================================

# Where the API's cached prompt tokens of the call in progress go.
_cached: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar("task8_cached", default=None)


class _Completions:
    """chat.completions of a client: create() as the client's, noting the cached prompt tokens."""

    def __init__(self, completions: Any) -> None:
        self._completions = completions

    def create(self, **body: Any) -> Any:
        response = self._completions.create(**body)
        holder = _cached.get()
        usage = getattr(response, "usage", None)
        details = getattr(usage, "prompt_tokens_details", None) if usage is not None else None
        cached = getattr(details, "cached_tokens", None) if details is not None else None
        if holder is not None and cached is not None:
            holder["cached_tokens"] = cached
        return response


class _Chat:
    def __init__(self, chat: Any) -> None:
        self.completions = _Completions(chat.completions)


class _Client:
    """The client task 8 made, with chat.completions.create noting cached tokens; nothing else of it is used."""

    def __init__(self, client: Any) -> None:
        self.chat = _Chat(client.chat)


_clients: dict[int, _Client] = {}


def llm_client(settings: Any = None) -> _Client:
    client = _TASK8["llm_client"](settings)
    wrapped = _clients.get(id(client))
    if wrapped is None:
        wrapped = _clients[id(client)] = _Client(client)
    return wrapped


def model_completion(stage: str, history: list[list[Any]], usage: dict[str, Any]) -> str:
    """task 8's model call; usage also gets cached_tokens when the API reports them."""

    holder: dict[str, Any] = {}
    token = _cached.set(holder)
    try:
        return _TASK8["model_completion"](stage, history, usage)
    finally:
        _cached.reset(token)
        if "cached_tokens" in holder:
            usage["cached_tokens"] = holder["cached_tokens"]


def run_on_dbos(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """task 8's run, recording the family's K (history)."""

    return {**_TASK8["run_on_dbos"](*args, **kwargs), "history": _installed["history"]}


# ============================================================
# The test seam: one booking right after the first search
# ============================================================

def booking_args(req: dict[str, Any]) -> dict[str, Any]:
    """book_reservation's arguments for req: the customer and the companion at the target's price."""

    n = fixture_number(req)
    ids = common.fixture_ids(n)
    return {
        "user_id": ids["customer_id"],
        "origin": common.ORIGIN,
        "destination": common.DESTINATION,
        "flight_type": "one_way",
        "cabin": "economy",
        "flights": [{"flight_number": common.TARGET_FLIGHT, "date": req["date"]}],
        "passengers": [common.customer(n), req["companion"]],
        "payment_methods": [{"payment_id": ids["certificate_id"], "amount": 2 * common.TARGET_PRICE}],
        "total_baggages": 0,
        "nonfree_baggages": 0,
        "insurance": "no",
    }


def book_directly(req: dict[str, Any]) -> dict[str, Any]:
    """req's booking, committed in a SERIALIZABLE transaction of its own (no DBOS)."""

    from sqlalchemy.orm import Session

    engine = sa.create_engine(common.database_url(common.TASK8_DATABASE))
    try:
        with Session(engine) as session, session.begin():
            session.connection(execution_options={"isolation_level": "SERIALIZABLE"})
            return common.book_reservation(session, booking_args(req), req["request_id"], req["new_booking_id"])
    finally:
        engine.dispose()


def book_once_after_search(req: dict[str, Any]) -> Callable[..., None]:
    done: list[bool] = []

    def hook(request_id: str | None = None, **info: Any) -> None:
        if not done:
            done.append(True)
            book_directly(req)

    return hook


# ============================================================
# Install
# ============================================================

_installed: dict[str, Any] = {"history": None, "saved": {}}


def history_from_env(environ: Any = os.environ) -> int:
    history = int(environ.get("TASK8_HISTORY", "1"))
    check_history(history)
    return history


def install(history: int | None = None, environ: Any = os.environ) -> None:
    """
    Point task8_common's names at the family's for K reservations
    (TASK8_HISTORY by default), in this process only; uninstall() puts
    task 8's back. K > 1 needs the four-call task.
    """

    if _installed["history"] is not None:
        raise RuntimeError(f"already installed with history {_installed['history']}")
    history = history_from_env(environ) if history is None else history
    check_history(history)
    if history > 1 and common.REASONING_CALLS != 4:
        raise ValueError("the task family needs the four-call task (TASK8_REASONING_CALLS=4)")
    names: dict[str, Any] = {
        "model_completion": model_completion,
        "llm_client": llm_client,
        "run_on_dbos": run_on_dbos,
    }
    if history > 1:
        names.update({
            "task8_body": history_body,
            "STAGES": STAGES,
            "SYSTEM_PROMPT": SYSTEM_PROMPT,
            "STAGE_PROMPTS": STAGE_PROMPTS,
            "PROMPT_SHA256": PROMPT_SHA256,
            "scripted_answer": scripted_answer,
            "parse_answer": parse_answer,
            "prepare_business_database": prepare_business_database,
            "business_check": business_check,
        })
    injections = dict(common.INJECTIONS)
    booked = environ.get("TASK8_HISTORY_BOOK_AFTER_SEARCH")
    if booked:
        injections["after_search"] = book_once_after_search(json.loads(booked))
    names["INJECTIONS"] = injections
    _installed["saved"] = {name: getattr(common, name) for name in names}
    for name, value in names.items():
        setattr(common, name, value)
    _installed["history"] = history


def uninstall() -> None:
    for name, value in _installed["saved"].items():
        setattr(common, name, value)
    _installed["saved"] = {}
    _installed["history"] = None


@contextlib.contextmanager
def installed(history: int, environ: Any = None) -> Iterator[None]:
    install(history, {} if environ is None else environ)
    try:
        yield
    finally:
        uninstall()


# ============================================================
# Model check
# ============================================================

def model_check(
    history: int,
    requests: int = 4,
    views: tuple[str, ...] = tuple(common.VIEWS),
) -> list[dict[str, Any]]:
    """
    task8_common.model_check for the family: the configured model (LLM) on
    the first requests of a private manifest with K reservations each, one
    at a time and without DBOS, in each view; every request's tool calls
    in one SERIALIZABLE transaction, rolled back. Each line also lists the
    request's model calls (stage, time, tokens), for the call times per
    stage.
    """

    from sqlalchemy.orm import Session

    with installed(history):
        manifest = make_manifest(history, requests, "private", seed=0, requests_per_worker=1)
        common.prepare_business_database(manifest)
        engine = sa.create_engine(common.database_url(common.TASK8_DATABASE))
        lines = []
        try:
            for name in views:
                for req in manifest["requests"]:
                    with common._executions_lock:
                        common._trace.pop(req["request_id"], None)
                    started = time.monotonic()
                    with Session(engine) as session:
                        session.connection(execution_options={"isolation_level": "SERIALIZABLE"})

                        def db(tool: str, **args: Any) -> Any:
                            return common.TOOLS[tool](session, **args)

                        with common.request_deadline(), common.request_context(req["request_id"]):
                            try:
                                result = common.task8_body(req, db, common.reasoning_call, common.VIEWS[name])
                            except Exception as e:
                                why = common.deadline_detail(e)
                                result = common.ended(req, "timed_out", why) if why else common.ended(
                                    req, "failed", f"{type(e).__name__}: {e}"
                                )
                        session.rollback()
                    events = common.request_trace(req["request_id"])
                    lines.append({
                        "view": name,
                        "request_id": req["request_id"],
                        "outcome": result["outcome"],
                        "detail": result["detail"],
                        "seconds": round(time.monotonic() - started, 3),
                        "model_usage": common.model_usage(events),
                        "calls": [
                            {k: e[k] for k in ("stage", "seconds", "model_seconds", "prompt_tokens",
                                               "completion_tokens", "cached_tokens", "retries", "error")
                             if k in e}
                            for e in events if e["kind"] == "reason"
                        ],
                        "reply": result["reply"],
                    })
        finally:
            engine.dispose()
    return lines


def stage_times(lines: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Each stage's calls in the model check: count, mean time, mean prompt tokens."""

    by_stage: dict[str, list[dict[str, Any]]] = {}
    for line in lines:
        for call in line["calls"]:
            by_stage.setdefault(call["stage"], []).append(call)
    return {
        stage: {
            "calls": len(calls),
            "seconds_mean": round(sum(c["seconds"] for c in calls) / len(calls), 3),
            "prompt_tokens_mean": round(sum(c.get("prompt_tokens", 0) for c in calls) / len(calls), 1),
        }
        for stage, calls in by_stage.items()
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    commands = parser.add_subparsers(dest="command", required=True)
    check_parser = commands.add_parser(
        "model-check",
        help="run requests of the family through the configured model (TASK8_LLM_*), without DBOS, rolled back",
    )
    check_parser.add_argument("--history", type=int, required=True, help="K, the reservations each customer holds")
    check_parser.add_argument("--requests", type=int, default=4, help="requests per view (default 4)")
    check_parser.add_argument("--views", default=",".join(common.VIEWS), help="comma-separated: full, facts")
    check_parser.add_argument("--write", type=Path, help="write the lines to this JSON file")
    args = parser.parse_args()

    if common.LLM.backend == "scripted":
        raise SystemExit("TASK8_LLM is scripted, which calls no model: set TASK8_LLM=fake or real")
    views = tuple(args.views.split(","))
    unknown = set(views) - set(common.VIEWS)
    if unknown:
        raise SystemExit(f"unknown views: {', '.join(sorted(unknown))}")
    record = {**common.llm_record(), "prompt_sha256": prompt_sha256(args.history)}
    print(f"{record['backend']} model {record['model']}, K = {args.history}, "
          f"prompts {record['prompt_sha256'][:12]}", flush=True)
    lines = model_check(args.history, args.requests, views)
    for line in lines:
        usage = line["model_usage"]
        print(
            f"{line['view']:5} {line['request_id']}: {line['outcome']}, {line['seconds']:.2f} s, "
            f"{usage['calls']} calls, model {usage['model_seconds']:.2f} s, tokens "
            f"{usage['prompt_tokens']} + {usage['completion_tokens']}, retries {usage['retries']}"
            + (f"; {line['detail']}" if line["outcome"] != "booked" else "")
        )
    times = stage_times(lines)
    for stage, t in times.items():
        print(f"  {stage:16} {t['calls']:3} calls, {t['seconds_mean']:.2f} s, {t['prompt_tokens_mean']:.0f} prompt tokens")
    booked = sum(1 for line in lines if line["outcome"] == "booked")
    print(f"{booked} of {len(lines)} booked as task 8 expects")
    if args.write is not None:
        args.write.write_text(json.dumps({"llm": record, "history": args.history, "stage_times": times,
                                          "lines": lines}, indent=2))
    sys.exit(0 if booked == len(lines) else 1)


if __name__ == "__main__":
    main()
