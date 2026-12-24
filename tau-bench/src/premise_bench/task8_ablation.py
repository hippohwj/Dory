"""
The ablation of Dory's optimizations on task 8 (the design: the Claude Doc
"Dory Optimizations and Ablation Design", tabs "Implementation:
experiment" and "Implementation: observation reduction"). It stacks the
optimizations one at a time on two agents and moves the shared search
through the task:

- the task: experiment 2(c)'s history family at K = 7 (task8_history),
  N = 10 reasoning calls, with the search moved so that a = 2, 4, 6 or 8
  calls follow it (ablation_body);
- the agents: react, task8_dory's dory variant, where every call sees
  the whole history; workflow, its dory-facts variant with facts_view
  pointed at the declared-input view, where each call sees only the
  entries it declares, as they returned them (nothing shrunk);
- the configurations: C0 (repair_mode prefix, the raw search,
  early_validation off), C1 (repair_mode selective_reuse), C2 (the
  predicate search, task8_tools), C3 (early_validation repair), and C2-observe, a
  diagnostic (early_validation observe). Dory's two settings go into
  task8_common.DORY_EXTRA, which task8_dory.dory_settings() merges.

install() points task8_common's names at the ablation's in this process
only, the way task8_history does (and installs the history family with
K = 7 first if it is not): the body, the prompts (one set for every
position and agent; only confirm_booking's sentence on the search result
differs, rendered from the run's search ToolSpec, so each tool variant
has its own PROMPT_SHA256 and reasoning version), the scripted answers
and their parsing (search_params asks only for the route and the date;
confirm_booking picks the flight, the most recent opened trip on the
route), search_facts for both search shapes, the consistency check
(the flags or the seats the search saw against the audit's seats_before,
and the fare), the business check (with the seats an injected hold
took), the model's client (each call also records its 429s and the time
spent waiting to retry), run_on_dbos (the run records its configuration
and the writes injected, and each record its exposure window: window(),
from a timeline of Dory's events kept per workflow), and Dory's event
patterns (claims, early checks, misses and repairs, the reasoning
executions split into first runs and reruns, db steps outside V).
uninstall() puts everything back.

The configuration comes as JSON in TASK8_ABLATION:
{"position": 8, "line": "C3"}, or the fields themselves (position,
repair_mode, early_validation, search). A mechanism test's write comes in
TASK8_ABLATION_INJECT: {"point": "after_search" | "after_review_<i>",
"write": "price_change" | "seat_hold"}: the first time the body passes
the point, one b_oltp transaction on the request's row (a fare step up
the ladder, or a hold of two seats) commits in a SERIALIZABLE transaction
of its own.

task8_ablation_method installs and runs one agent; from tau-bench/, a
model check before the sweep (the business database is reset; every
request is rolled back):

    TASK8_LLM=real TASK8_LLM_MODEL=gpt-4o TASK8_LLM_BASE_URL=... TASK8_LLM_API_KEY=... \\
        PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core:../toolspec \\
        python -m premise_bench.task8_ablation model-check --position 2,4,6,8 --search raw,predicate
"""

from __future__ import annotations

import argparse
import contextvars
import dataclasses
import hashlib
import json
import logging
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

import sqlalchemy as sa

from premise_bench import task8_common as common
from premise_bench import task8_history as hist
from premise_bench import task8_tools as tools
from toolspec import ToolSpec, check_observation


HISTORY = 7  # K: the reservations a task opens (N = K + 3 reasoning calls)
POSITIONS = (2, 4, 6, 8)  # a: the reasoning calls after the search

# "selective_reuse" is "lineage" in the result sets up to 2026-12.
REPAIR_MODES = ("selective_reuse", "prefix")
EARLY_VALIDATION = ("off", "observe", "repair")
LINES = {
    "C0": {"repair_mode": "prefix", "search": "raw", "early_validation": "off"},
    "C1": {"repair_mode": "selective_reuse", "search": "raw", "early_validation": "off"},
    "C2": {"repair_mode": "selective_reuse", "search": "predicate", "early_validation": "off"},
    "C2-observe": {
        "repair_mode": "selective_reuse", "search": "predicate", "early_validation": "observe",
    },
    "C3": {"repair_mode": "selective_reuse", "search": "predicate", "early_validation": "repair"},
}
AGENTS = {"react": "dory", "workflow": "dory-facts"}  # agent -> task8_dory's variant


# ============================================================
# Configuration
# ============================================================

@dataclasses.dataclass(frozen=True)
class Configuration:
    """One line at one position: Dory's two settings, the search's shape and a."""

    position: int
    repair_mode: str = "selective_reuse"
    early_validation: str = "off"
    search: str = "raw"

    def __post_init__(self) -> None:
        if not 2 <= self.position <= HISTORY + 1:
            raise ValueError(f"position {self.position}: 2 to {HISTORY + 1} calls after the search")
        if self.repair_mode not in REPAIR_MODES:
            raise ValueError(f"repair_mode {self.repair_mode!r}: one of {', '.join(REPAIR_MODES)}")
        if self.early_validation not in EARLY_VALIDATION:
            raise ValueError(f"early_validation {self.early_validation!r}: one of {', '.join(EARLY_VALIDATION)}")
        if self.search not in tools.VARIANTS:
            raise ValueError(f"search {self.search!r}: one of {', '.join(tools.VARIANTS)}")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Configuration:
        """{"position": a, "line": "C3"} or the fields themselves; a field given beside a line overrides it."""

        data = dict(data)
        line = data.pop("line", None)
        fields = {}
        if line is not None:
            if line not in LINES:
                raise ValueError(f"line {line!r}: one of {', '.join(LINES)}")
            fields.update(LINES[line])
        unknown = set(data) - {f.name for f in dataclasses.fields(cls)}
        if unknown:
            raise ValueError(f"unknown ablation settings: {sorted(unknown)}")
        fields.update(data)
        if "position" not in fields:
            raise ValueError("the configuration needs a position")
        return cls(**fields)

    @property
    def line(self) -> str | None:
        settings = {k: getattr(self, k) for k in ("repair_mode", "search", "early_validation")}
        return next((name for name, line in LINES.items() if line == settings), None)

    def dory_settings(self) -> dict[str, str]:
        return {"repair_mode": self.repair_mode, "early_validation": self.early_validation}

    def to_dict(self) -> dict[str, Any]:
        return {**dataclasses.asdict(self), "line": self.line}


def configuration_from_env(environ: Any = os.environ) -> Configuration:
    text = environ.get("TASK8_ABLATION")
    if not text:
        raise ValueError("TASK8_ABLATION is not set: a JSON object such as {\"position\": 8, \"line\": \"C3\"}")
    return Configuration.from_dict(json.loads(text))


# ============================================================
# Views
# ============================================================

# What each call of the workflow agent reads, as the entries' keys (a key
# ending in "_" stands for all of past_1, past_2, ...). None: everything.
DECLARED: dict[str, tuple[str, ...] | None] = {
    "pick_history": ("request", "user"),
    "review_history": ("request", "user", "pick", "past_", "review_"),
    "search_params": ("request",),
    "confirm_booking": None,
    "final_response": ("request", "proposal", "booking", "booking_error"),
}


def _declared(key: str, keys: tuple[str, ...]) -> bool:
    return any(key == k or (k.endswith("_") and key.startswith(k)) for k in keys)


def react_view(history: list[list[Any]], stage: str) -> list[list[Any]]:
    """The react agent: every call sees the whole history."""

    return common.full_view(history)


def declared_view(history: list[list[Any]], stage: str) -> list[list[Any]]:
    """
    The workflow agent: each call sees only the entries its stage declares,
    as they returned them. It selects entries and never rebuilds their
    values, so each value keeps the step it came from (lineage).
    """

    keys = DECLARED[stage]
    return [list(entry) for entry in history if keys is None or _declared(entry[0], keys)]


VIEWS = {"react": react_view, "workflow": declared_view}


# ============================================================
# Prompts and answers
# ============================================================

_PARAMS = '"params" (the flight to search for)'
if _PARAMS not in hist.SYSTEM_PROMPT:
    raise RuntimeError("the history family's system prompt no longer describes params as expected")
SYSTEM_PROMPT = hist.SYSTEM_PROMPT.replace(
    _PARAMS,
    '"params" (the route and the date to search; the search may come before, '
    "between or after the reservations are opened)",
)

SEARCH_KEYS = ("origin", "destination", "date")
SEARCH_PARAMS_PROMPT = """\
Stage search_params. Say what to search for: the origin and the destination \
of the trip the request asks for, and the date it asks for, as YYYY-MM-DD.
Answer: {"origin": "<airport code>", "destination": "<airport code>", \
"date": "YYYY-MM-DD"}"""

_FLIGHT_RULE = (
    '- The flight is params\' flight_number on params\' date. "search" is either the list of flights found '
    "(take the one with that flight_number: its fare is prices.economy, its free seats "
    'available_seats.economy) or a summary of that flight: {"flight_number", "price" (the economy fare), '
    '"seats_for_2", "seats_for_1"} (whether 2 or 1 economy seats are free). If the search has no such flight '
    "(or is null), do not book."
)
if _FLIGHT_RULE not in hist.STAGE_PROMPTS["confirm_booking"]:
    raise RuntimeError("the history family's confirm_booking prompt no longer names the flight as expected")


def flight_rule(search: ToolSpec) -> str:
    """
    confirm_booking's rule for the flight, with the search result described
    by the run's search tool: its description, and where that flight's
    economy seats are (the counts, or the flags of a reduced search).

    The trip is the one the last review named (B7: asked to find it again
    from the reservations, gpt-4o sometimes took HAT139). In every request
    the target trip is past_1 and the one reservation opened after the
    last review (past_7) is on another route, so the last review's
    candidate is the trip scripted_answer books.
    """

    seats = (
        "whether it has free economy seats for one passenger and for two is that flight's "
        "seat_flags.economy.for_1 and seat_flags.economy.for_2"
        if search.reduced else "its free economy seats are that flight's available_seats.economy"
    )
    return (
        "- The flight is the customer's most recent trip on the request's route, which the reviews have "
        "already found: the reservation the last review (the \"review_<i>\" with the highest i) names as "
        'candidate_reservation_id. Take that reservation from the ones opened ("past_1", "past_2", ...) and its '
        "first flight's flight_number, on params' date; do not choose the trip again. "
        f'"search" is what the tool {search.name} returned. Its description: "{search.description}" '
        f"Take the flight with that flight_number: its fare is that flight's prices.economy, and {seats}. "
        "Read them from that flight only; the other flights found do not matter. If the search has no such "
        "flight, do not book."
    )


_CHECK = '{"check": {"fare": <the economy fare>,'
if hist.STAGE_PROMPTS["confirm_booking"].count(_CHECK) != 1:
    raise RuntimeError("the history family's confirm_booking prompt no longer has the check as expected")


def check_start(search: ToolSpec) -> str:
    """
    The check's first entries: the reservation the last review named, its
    flight and what the search says of that flight's economy seats, then
    the fare.
    """

    seats = "<that flight's seat_flags.economy>" if search.reduced else "<that flight's available_seats.economy>"
    return (
        '{"check": {"reservation": "<the last review\'s candidate_reservation_id>", '
        f'"flight": "<that reservation\'s first flight_number>", "seats": {seats}, "fare": <the economy fare>,'
    )


def stage_prompts(search: ToolSpec) -> dict[str, str]:
    confirm = hist.STAGE_PROMPTS["confirm_booking"].replace(_FLIGHT_RULE, flight_rule(search))
    return {
        **hist.STAGE_PROMPTS,
        "search_params": SEARCH_PARAMS_PROMPT,
        "confirm_booking": confirm.replace(_CHECK, check_start(search)),
    }


def prompt_sha256(search: str) -> str:
    """The prompts' digest of a tool variant: the same at every position and for both agents."""

    prompts = stage_prompts(tools.VARIANTS[search]["search_direct_flight"])
    return hashlib.sha256(json.dumps([SYSTEM_PROMPT, prompts], sort_keys=True).encode()).hexdigest()


def target_trip(seen: dict[str, Any]) -> dict[str, Any] | None:
    """The opened reservation the request means: the most recent on its route."""

    return hist.most_recent_on_route(hist.opened(seen), hist.requested_route(seen["request"]))


def scripted_answer(stage: str, history: list[list[Any]]) -> dict[str, Any]:
    """
    The answer of a reasoning call, from its inputs alone: pick_history and
    review_history as the history family answers them; search_params the
    request's route and date; confirm_booking task 8's decision on the
    target trip's flight (the most recent opened trip on the route);
    final_response task 8's reply.
    """

    seen = dict(history)
    if stage in ("pick_history", "review_history"):
        return hist.scripted_answer(stage, history)
    if stage == "search_params":
        origin, destination = hist.requested_route(seen["request"])
        return {"origin": origin, "destination": destination, "date": common.requested_date(seen["request"])}
    if stage == "confirm_booking":
        target = target_trip(seen)
        if target is None:
            return {"action": "none", "reason": "no earlier trip on the requested route"}
        params = {**seen["params"], "flight_number": target["flights"][0]["flight_number"]}
        return hist._TASK8["scripted_answer"](stage, [*history, ["past", target], ["params", params]])
    return hist._TASK8["scripted_answer"](stage, history)


def parse_answer(stage: str, content: str) -> dict[str, Any]:
    """The history family's parsing, and search_params' three keys (a missing one is None)."""

    if stage != "search_params":
        return hist.parse_answer(stage, content)
    answer = common.json_object(content)
    if answer is None:
        return {"unparsed": content[:2000]}
    return {key: answer.get(key) for key in SEARCH_KEYS}


def search_facts(found: list[dict[str, Any]], flight_number: str) -> dict[str, Any] | None:
    """What confirm_booking decides on, from either search shape: a raw flight goes through seat_flags first."""

    for flight in found:
        if flight["flight_number"] == flight_number:
            flagged = flight if "seat_flags" in flight else tools.seat_flags(flight)
            economy = flagged["seat_flags"]["economy"]
            return {
                "flight_number": flight_number,
                "price": flight["prices"]["economy"],
                "seats_for_2": economy["for_2"],
                "seats_for_1": economy["for_1"],
            }
    return None


# ============================================================
# The task
# ============================================================

def ablation_body(
    req: dict[str, Any],
    db: Callable[..., Any],
    reason: Callable[[str, list[list[Any]]], dict[str, Any]],
    view: Callable[[list[list[Any]], str], list[list[Any]]] | None = None,
) -> dict[str, Any]:
    """
    One request, task8_body's contract, with the search at the installed
    position: get_user_details and pick_history; j reservations opened,
    each followed by review_history and the injection point
    after_review_<i>; search_params, the search and after_search; the
    other reservations, a review after each but the last (and its
    after_review_<i>); confirm_booking, the booking and final_response.
    j = K + 1 - a, so a calls follow the search. view(history, stage)
    decides what a call sees (react_view when none is given). Every
    answer but final_response's must agree with the scripted one, else
    the request ends as agent_error before it books anything; its detail
    has the parsed answer and, from a model, the text it wrote.

    The record also holds what the search said of the target trip's
    flight: search_seats (the economy count, with the raw search; None
    with the predicate search, which shows none), search_flags (its
    economy flags, in both shapes) and search_price (its economy fare).
    """

    view = view or react_view
    position = _installed["config"].position
    history: list[list[Any]] = [["request", req["request_text"]]]
    result: dict[str, Any] = {
        "request_id": req["request_id"],
        "outcome": None,
        "booking": None,
        "reply": None,
        "search_seats": None,
        "search_flags": None,
        "search_price": None,
        "detail": None,
    }

    def ask(stage: str) -> dict[str, Any]:
        inputs = view(history, stage)
        answer = reason(stage, inputs)
        if stage != "final_response" and not common.agrees(stage, answer, scripted_answer(stage, inputs)):
            raise common.AgentError(f"{stage} answered {answer!r}{written_by_model(req['request_id'], stage)}")
        return answer

    def open_reservation(i: int, reservation_id: str, review: bool) -> str | None:
        past = db("get_reservation_details", reservation_id=reservation_id)
        history.append([f"past_{i}", past])
        if not review:
            return None
        answer = ask("review_history")
        history.append([f"review_{i}", answer])
        common.inject(f"after_review_{i}", date=req["date"])
        return answer["next_reservation_id"]

    try:
        user = db("get_user_details", user_id=req["customer_id"])
        history.append(["user", user])
        pick = ask("pick_history")
        history.append(["pick", pick])
        count = len(user["reservations"])
        before = count + 1 - position
        if not 0 <= before < count:
            raise ValueError(f"position {position} needs 1 to {count + 1} calls after the search")
        next_id = pick["reservation_id"]
        for i in range(1, before + 1):
            next_id = open_reservation(i, next_id, review=True)
        params = ask("search_params")
        history.append(["params", params])
        found = db(
            "search_direct_flight",
            origin=params["origin"],
            destination=params["destination"],
            date=params["date"],
        )
        history.append(["search", found])
        common.inject("after_search", date=req["date"])
        for i in range(before + 1, count + 1):
            next_id = open_reservation(i, next_id, review=i < count)
        record_search(result, dict(history), found)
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


def record_search(result: dict[str, Any], seen: dict[str, Any], found: list[dict[str, Any]]) -> None:
    """search_seats, search_flags and search_price of the target trip's flight, for the consistency check."""

    target = target_trip(seen)
    number = None if target is None else target["flights"][0]["flight_number"]
    wanted = next((f for f in found if f["flight_number"] == number), None)
    if wanted is None:
        return
    result["search_price"] = wanted["prices"]["economy"]
    if "available_seats" in wanted:
        result["search_seats"] = wanted["available_seats"]["economy"]
        result["search_flags"] = tools.flags(wanted["available_seats"]["economy"])
    else:
        result["search_flags"] = dict(wanted["seat_flags"]["economy"])


# ============================================================
# Checks
# ============================================================

def consistency_check(database: str, results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    The booked requests whose search saw other inventory or another fare
    than the booking's transaction: search_seats (the raw search) or
    search_flags (the predicate search) against the flags of the audit's
    seats_before, which the booking read before it took the seats, and
    search_price against the audit's charge / passengers. The value at
    commit is not the reference: a booking that takes the last two seats
    leaves none, and "seats for 2" was right.
    """

    engine = sa.create_engine(common.database_url(database))
    try:
        with engine.connect() as conn:
            audit = {
                request_id: (seats_before, charge, passengers)
                for request_id, seats_before, charge, passengers in conn.execute(
                    sa.text("SELECT request_id, seats_before, charge, passengers FROM booking_audit")
                ).all()
            }
    finally:
        engine.dispose()
    found = []
    for r in results:
        if r["outcome"] != "booked":
            continue
        before, charge, passengers = audit.get(r["request_id"], (None, None, None))
        price = None if charge is None else charge // passengers if charge % passengers == 0 else charge / passengers
        if r.get("search_seats") is not None:
            seats_ok = r["search_seats"] == before
        else:
            seats_ok = before is not None and check_observation(tools.flags, before, r.get("search_flags"))
        if not seats_ok or r.get("search_price") != price:
            found.append({
                "request_id": r["request_id"],
                "search_seats": r.get("search_seats"),
                "search_flags": r.get("search_flags"),
                "seats_before": before,
                "search_price": r.get("search_price"),
                "booking_price": price,
            })
    return found


def business_check(
    database: str,
    manifest: dict[str, Any],
    results: list[dict[str, Any]],
    held: dict[str, int] | None = None,
) -> list[str]:
    """The installed business check, with the seats an injected hold took counted as held."""

    held = dict(held or {})
    for write in _installed["injected"]:
        if write["write"] == "seat_hold":
            held[write["date"]] = held.get(write["date"], 0) + write["seats"]
    return _installed["saved"]["business_check"](database, manifest, results, held or None)


# ============================================================
# The mechanism tests' write
# ============================================================

INJECT_POINTS = ("after_search", *(f"after_review_{i}" for i in range(1, HISTORY)))
WRITES = ("price_change", "seat_hold")


def commit_write(write: str, date: str) -> dict[str, Any]:
    """One b_oltp transaction on HAT271 on date, committed: a fare step up the ladder, or a hold of two seats."""

    from premise_bench import b_oltp
    from premise_bench import task8_b_oltp as tb

    workload = tb.Task8Workload({"requests": [{"date": date, "target_group": None}]})
    kind, params = ("price_change", {"direction": "up"}) if write == "price_change" else ("seat_hold", {"direction": "hold"})
    engine = tb.engine(1)
    try:
        with engine.connect() as conn:
            workload.prepare(conn)  # the template's prices, read in a transaction of their own
            conn.rollback()
            outcome, _, codes = b_oltp.transaction(
                conn, lambda c: workload.execute(c, kind, date, params), code_of=tb.CODE_OF
            )
    finally:
        engine.dispose()
    if outcome is None or outcome.outcome != "committed":
        raise RuntimeError(f"the injected {write} on {date} did not commit: {codes}")
    seats = tb.HOLD_STEP if write == "seat_hold" else 0
    return {"write": write, "date": date, "seats": seats, **outcome.fields}


def injection(point: str, write: str) -> Callable[..., None]:
    """A hook for INJECTIONS[point] that commits the write the first time the body passes the point."""

    if point not in INJECT_POINTS:
        raise ValueError(f"injection point {point!r}: one of {', '.join(INJECT_POINTS)}")
    if write not in WRITES:
        raise ValueError(f"injected write {write!r}: one of {', '.join(WRITES)}")

    lock, taken = threading.Lock(), []

    def hook(request_id: str | None = None, date: str | None = None, **info: Any) -> None:
        with lock:  # requests that pass the point together: only the first writes
            if taken:
                return
            taken.append(request_id)
        if date is None:
            raise RuntimeError(f"{point}: the body passed no date")
        done = commit_write(write, date)
        _installed["injected"].append({"point": point, "request_id": request_id, **done})

    return hook


# ============================================================
# The model's client: 429s and the time waiting to retry
# ============================================================

_waits: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar("task8_ablation_waits", default=None)


class _Completions:
    """chat.completions.create as the client's, counting 429s and the time between a failure and the next try."""

    def __init__(self, completions: Any) -> None:
        self._completions = completions

    def create(self, **body: Any) -> Any:
        holder = _waits.get()
        if holder is not None and "failed_at" in holder:
            holder["retry_wait_seconds"] += time.monotonic() - holder.pop("failed_at")
        try:
            return self._completions.create(**body)
        except Exception as e:
            if holder is not None:
                holder["failed_at"] = time.monotonic()
                if getattr(e, "status_code", None) == 429:
                    holder["rate_limited"] += 1
            raise


class _Chat:
    def __init__(self, chat: Any) -> None:
        self.completions = _Completions(chat.completions)


class _Client:
    def __init__(self, client: Any) -> None:
        self.chat = _Chat(client.chat)


_clients: dict[int, _Client] = {}


def llm_client(settings: Any = None) -> _Client:
    client = _installed["saved"]["llm_client"](settings)
    wrapped = _clients.get(id(client))
    if wrapped is None:
        wrapped = _clients[id(client)] = _Client(client)
    return wrapped


# Per request, the stage and the text of the model's latest answer, so that
# an agent error shows what parse_answer drops (confirm_booking's check).
_written: dict[str, tuple[str, str]] = {}
WRITTEN_CHARS = 4000


def written_by_model(request_id: str, stage: str) -> str:
    """The text the model wrote for the request's latest call, if it was this stage's; '' otherwise."""

    written = _written.get(request_id)
    if written is None or written[0] != stage:
        return ""
    return f"; the model wrote {written[1][:WRITTEN_CHARS]!r}"


def model_completion(stage: str, history: list[list[Any]], usage: dict[str, Any]) -> str:
    """
    The installed model call; usage also gets rate_limited (429s) and
    retry_wait_seconds, and the answer's text is kept for written_by_model.
    """

    holder: dict[str, Any] = {"rate_limited": 0, "retry_wait_seconds": 0.0}
    token = _waits.set(holder)
    try:
        content = _installed["saved"]["model_completion"](stage, history, usage)
    finally:
        _waits.reset(token)
        usage["rate_limited"] = holder["rate_limited"]
        usage["retry_wait_seconds"] = round(holder["retry_wait_seconds"], 6)
    request_id = common._current_request.get()
    if request_id is not None:
        _written[request_id] = (stage, content)
    return content


def run_on_dbos(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """
    The installed run, recording the configuration, its prompts' digest
    and the writes injected, and each record's exposure window (window(),
    from the run's Dory timeline).
    """

    config = _installed["config"]
    on_launch = kwargs.get("on_launch")

    def launched() -> dict[str, Any] | None:
        # After DBOS's launch and the method's own on_launch, which sets the
        # handlers already on the "dory" logger to DORY_LOG_LEVEL: the
        # timeline goes on last, at DEBUG.
        extra = on_launch() if on_launch is not None else None
        logger = logging.getLogger("dory")
        timeline = _installed["timeline"]
        if timeline not in logger.handlers:
            logger.addHandler(timeline)
        timeline.setLevel(logging.DEBUG)
        return extra

    result = _installed["saved"]["run_on_dbos"](*args, **{**kwargs, "on_launch": launched})
    manifest = args[2] if len(args) > 2 else kwargs["manifest"]
    workflow_id = kwargs.get("workflow_id")
    timeline = _installed["timeline"]
    if workflow_id is not None and timeline is not None:
        requests = {req["request_id"]: req for req in manifest["requests"]}
        for record in result["records"]:
            req = requests.get(record["request_id"])
            if req is not None:
                record["window"] = window(timeline.of(workflow_id(req)))
    return {
        **result,
        "ablation": {**config.to_dict(), "prompt_sha256": common.PROMPT_SHA256},
        "injected": list(_installed["injected"]),
    }


# ============================================================
# The exposure window
# ============================================================

# The Dory events of a workflow the window needs, each kept with its time
# since the barrier's release (the clock of the trace and of b_oltp's events).
TIMELINE = {
    "run": re.compile(r" (SPECULATE|REPAIR) run the function"),
    "search": re.compile(r" (SPECULATE|REPAIR) run outside V \d+:\S*search_direct_flight"),
    "search_miss": re.compile(r" early miss \d+:\S*search_direct_flight"),
    "commit": re.compile(r" VALIDATE commit$"),
}


class Timeline(logging.Handler):
    """Per workflow, the TIMELINE events in their order, each with its time since the release."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.events: dict[str, list[tuple[str, float]]] = {}

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if not message.startswith("Dory "):
            return
        for name, pattern in TIMELINE.items():
            if pattern.search(message):
                at = common._since_release()
                if at is not None:
                    # handle() holds the handler's lock while emit() runs.
                    self.events.setdefault(message.split(" ", 2)[1], []).append((name, at))
                return

    def of(self, workflow_id: str) -> list[tuple[str, float]]:
        with self.lock:
            return list(self.events.get(workflow_id, []))


def window(events: list[tuple[str, float]]) -> dict[str, Any] | None:
    """
    The committing V's exposure window: from the search's last run outside
    V before V's commit (the observation that V validated: a run that
    claimed the search kept the earlier run's) to that commit. search_missed:
    an early check in the committing run found the search changed (only
    with early_validation observe; repair would have ended that run), so V
    matched only because the value came back. None: no commit, or no search
    before it.
    """

    commits = [i for i, (name, _) in enumerate(events) if name == "commit"]
    if not commits:
        return None
    end = commits[-1]
    searches = [i for i in range(end) if events[i][0] == "search"]
    if not searches:
        return None
    start = searches[-1]
    run = max((i for i in range(end) if events[i][0] == "run"), default=-1)
    return {
        "search_at": events[start][1],
        "commit_at": events[end][1],
        "seconds": round(events[end][1] - events[start][1], 6),
        "search_missed": any(events[i][0] == "search_miss" for i in range(run + 1, end)),
    }


# ============================================================
# Install
# ============================================================

# Dory's events the ablation counts besides DoryEvents' own.
DORY_PATTERNS = {
    "reasoning_claimed": r" REPAIR claim \d+:\S*reason\S*(:|$)",
    "early_checks": r" (SPECULATE|REPAIR) early check \d+:",
    "early_misses": r" (SPECULATE|REPAIR) early miss \d+:",
    "early_repairs": r" early repair: deviation at call \d+$",
    # The reasoning executions split: the first run, and the repairs.
    "reasoning_first_runs": r" SPECULATE execute \d+:\S*reason\S*$",
    "reasoning_reruns": r" REPAIR execute \d+:\S*reason\S*$",
    "db_outside_v": r" (SPECULATE|REPAIR) run outside V \d+:",
}

_installed: dict[str, Any] = {
    "config": None, "saved": {}, "history": False, "patterns": None, "injected": [], "timeline": None,
}


def install(config: Configuration | None = None, environ: Any = os.environ) -> Configuration:
    """
    Point task8_common's names at the ablation's for config
    (TASK8_ABLATION by default) in this process, and its tools at the
    configuration's search; the history family (K = 7) first, if it is
    not installed. A write to inject comes from TASK8_ABLATION_INJECT.
    """

    from premise_bench.task7_dory_common import DoryEvents

    if _installed["config"] is not None:
        raise RuntimeError(f"already installed: {_installed['config']}")
    config = configuration_from_env(environ) if config is None else config
    injections = dict(common.INJECTIONS)
    inject = environ.get("TASK8_ABLATION_INJECT")
    if inject:
        spec = json.loads(inject)
        injections[spec["point"]] = injection(spec["point"], spec["write"])
    if hist._installed["history"] is None:
        hist.install(HISTORY, environ={})
        _installed["history"] = True
    elif hist._installed["history"] != HISTORY:
        raise RuntimeError(f"the history family is installed with K = {hist._installed['history']}, not {HISTORY}")
    tools.install(config.search)
    search = tools.VARIANTS[config.search]["search_direct_flight"]
    prompts = stage_prompts(search)
    names: dict[str, Any] = {
        "task8_body": ablation_body,
        "SYSTEM_PROMPT": SYSTEM_PROMPT,
        "STAGE_PROMPTS": prompts,
        "PROMPT_SHA256": prompt_sha256(config.search),
        "scripted_answer": scripted_answer,
        "parse_answer": parse_answer,
        "search_facts": search_facts,
        "facts_view": declared_view,
        "consistency_check": consistency_check,
        "business_check": business_check,
        "model_completion": model_completion,
        "llm_client": llm_client,
        "run_on_dbos": run_on_dbos,
        "DORY_EXTRA": config.dory_settings(),
        "INJECTIONS": injections,
    }
    _installed["saved"] = {name: getattr(common, name) for name in names}
    for name, value in names.items():
        setattr(common, name, value)
    _installed["patterns"] = DoryEvents.PATTERNS
    DoryEvents.PATTERNS = {**DoryEvents.PATTERNS, **DORY_PATTERNS}
    _installed["injected"] = []
    _installed["timeline"] = Timeline()  # on the "dory" logger once DBOS has launched (run_on_dbos)
    _installed["config"] = config
    return config


def uninstall() -> None:
    from premise_bench.task7_dory_common import DoryEvents

    if _installed["config"] is None:
        return
    for name, value in _installed["saved"].items():
        setattr(common, name, value)
    DoryEvents.PATTERNS = _installed["patterns"]
    logging.getLogger("dory").removeHandler(_installed["timeline"])
    tools.uninstall()
    if _installed["history"]:
        hist.uninstall()
    _installed.update(config=None, saved={}, history=False, patterns=None, injected=[], timeline=None)
    _written.clear()


def installed() -> Configuration | None:
    return _installed["config"]


# ============================================================
# Model check
# ============================================================

def model_check(
    positions: tuple[int, ...] = POSITIONS,
    searches: tuple[str, ...] = tuple(tools.VARIANTS),
    views: tuple[str, ...] = tuple(VIEWS),
    requests: int = 2,
) -> list[dict[str, Any]]:
    """
    The configured model (LLM) on the first requests of a private manifest
    (K = 7), at each position, with each search and in each agent's view,
    one at a time and without DBOS; each request's tool calls in one
    SERIALIZABLE transaction, rolled back. Dory's settings do not matter
    here: there is no Dory.
    """

    lines = []
    for search in searches:
        for position in positions:
            install(Configuration(position=position, search=search), environ={})
            try:
                manifest = hist.make_manifest(HISTORY, requests, "private", seed=0, requests_per_worker=1)
                common.prepare_business_database(manifest)
                engine = sa.create_engine(common.database_url(common.TASK8_DATABASE))
                try:
                    for name in views:
                        for req in manifest["requests"]:
                            lines.append(_check_one(engine, req, search, position, name))
                finally:
                    engine.dispose()
            finally:
                uninstall()
    return lines


def _check_one(engine: sa.Engine, req: dict[str, Any], search: str, position: int, view: str) -> dict[str, Any]:
    from sqlalchemy.orm import Session

    with common._executions_lock:
        common._trace.pop(req["request_id"], None)
    started = time.monotonic()
    with Session(engine) as session:
        session.connection(execution_options={"isolation_level": "SERIALIZABLE"})

        def db(tool: str, **args: Any) -> Any:
            return common.TOOLS[tool](session, **args)

        with common.request_deadline(), common.request_context(req["request_id"]):
            try:
                result = common.task8_body(req, db, common.reasoning_call, VIEWS[view])
            except Exception as e:
                why = common.deadline_detail(e)
                result = common.ended(req, "timed_out", why) if why else common.ended(
                    req, "failed", f"{type(e).__name__}: {e}"
                )
        session.rollback()
    events = common.request_trace(req["request_id"])
    return {
        "search": search,
        "position": position,
        "view": view,
        "request_id": req["request_id"],
        "outcome": result["outcome"],
        "detail": result["detail"],
        "seen": {k: result.get(k) for k in ("search_seats", "search_flags", "search_price")},
        "seconds": round(time.monotonic() - started, 3),
        "model_usage": common.model_usage(events),
        "calls": [
            {k: e[k] for k in ("stage", "seconds", "model_seconds", "prompt_tokens", "completion_tokens",
                               "cached_tokens", "retries", "rate_limited", "retry_wait_seconds", "error")
             if k in e}
            for e in events if e["kind"] == "reason"
        ],
        "reply": result["reply"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser(
        "model-check", help="run requests through the configured model (TASK8_LLM_*), without DBOS, rolled back"
    )
    check.add_argument("--position", default=",".join(map(str, POSITIONS)), help="comma-separated a (default 2,4,6,8)")
    check.add_argument("--search", default=",".join(tools.VARIANTS), help="comma-separated: raw, predicate")
    check.add_argument("--views", default=",".join(VIEWS), help="comma-separated: react, workflow")
    check.add_argument("--requests", type=int, default=2, help="requests per position, search and view (default 2)")
    check.add_argument("--write", type=Path, help="write the lines to this JSON file")
    args = parser.parse_args()

    if common.LLM.backend == "scripted":
        raise SystemExit("TASK8_LLM is scripted, which calls no model: set TASK8_LLM=fake or real")
    positions = tuple(int(p) for p in args.position.split(","))
    searches = tuple(args.search.split(","))
    views = tuple(args.views.split(","))
    for name, chosen, known in (("search", searches, tools.VARIANTS), ("views", views, VIEWS)):
        if set(chosen) - set(known):
            raise SystemExit(f"--{name}: one of {', '.join(known)}")
    record = common.llm_record()
    print(f"{record['backend']} model {record['model']}; prompts "
          + ", ".join(f"{s} {prompt_sha256(s)[:12]}" for s in searches), flush=True)
    lines = model_check(positions, searches, views, args.requests)
    for line in lines:
        usage = line["model_usage"]
        print(
            f"{line['search']:9} a={line['position']} {line['view']:8} {line['request_id']}: {line['outcome']}, "
            f"{line['seconds']:.2f} s, {usage['calls']} calls, tokens {usage['prompt_tokens']} + "
            f"{usage['completion_tokens']}" + (f"; {line['detail']}" if line["outcome"] != "booked" else "")
        )
    times = hist.stage_times(lines)
    for stage, t in times.items():
        print(f"  {stage:16} {t['calls']:3} calls, {t['seconds_mean']:.2f} s, {t['prompt_tokens_mean']:.0f} prompt tokens")
    booked = sum(1 for line in lines if line["outcome"] == "booked")
    print(f"{booked} of {len(lines)} booked as task 8 expects")
    if args.write is not None:
        args.write.write_text(json.dumps({
            "llm": record, "prompts": {s: prompt_sha256(s) for s in searches},
            "stage_times": times, "lines": lines,
        }, indent=2))
    sys.exit(0 if booked == len(lines) else 1)


if __name__ == "__main__":
    main()
