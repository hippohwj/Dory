"""
Task 8's tools on the tool layer (toolspec, beside dory-core): the four
tools as ToolSpecs, the predicate search derived from the raw one, and
the two variants the ablation of Dory's optimizations runs with (the
design: the Claude Doc "Dory Optimizations and Ablation Design", tab
"Implementation: observation reduction").

- raw: today's tools. The search returns each flight's exact
  available_seats and prices.
- predicate: the search returns each flight as today but with
  available_seats replaced by seat_flags: per cabin, whether 1 and 2 seats
  are free (for_1, for_2), the party sizes a request books. Same SQL,
  same rows read and locks taken, same tool name: the agents call it as
  before. The booking still reads the exact count and the fare in its own
  db step and takes the seats in a conditional update, so a seat change
  that keeps the flags is no deviation, while a fare change still is.

install(variant) builds task8_common.TOOLS from a variant, each tool
traced as today (task8_common._traced: a "tool" event with the result's
digest), in this process only; every method looks its tools up there
when it calls them, so plain, long-ssi, dory and dory-facts all run the
variant's tools. For a reduced call it also traces a "tool_raw" event
with the raw result's digest beside the returned one (toolspec's hooks):
across a request's executions of the search, these show when the seats
changed and the flags did not. uninstall() puts today's table back.

The tools look task8_common's functions up when they run, so a family
that replaces them (none does today) still gets its own. Run with
../toolspec on the path, beside the others:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core:../toolspec
"""

from __future__ import annotations

from typing import Any, Callable

from toolspec import ToolCall, ToolSpec, Variant, add_listener, derive

from premise_bench import task8_common as common


CABINS = ("business", "economy", "basic_economy")
PARTY_SIZES = (1, 2)  # the customer alone, or with the companion


# ============================================================
# Schemas
# ============================================================

def _per_cabin(value: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {cabin: value for cabin in CABINS},
        "required": list(CABINS),
        "additionalProperties": False,
    }


_FLIGHT = {
    "flight_number": {"type": "string"},
    "origin": {"type": "string"},
    "destination": {"type": "string"},
    "status": {"type": "string"},
    "scheduled_departure_time_est": {"type": "string"},
    "scheduled_arrival_time_est": {"type": "string"},
    "date": {"type": ["string", "null"]},
    "prices": _per_cabin({"type": "integer", "minimum": 0}),
}
SEAT_FLAGS = _per_cabin({
    "type": "object",
    "properties": {f"for_{n}": {"type": "boolean"} for n in PARTY_SIZES},
    "required": [f"for_{n}" for n in PARTY_SIZES],
    "additionalProperties": False,
})


def _flights(seats_key: str, seats: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {**_FLIGHT, seats_key: seats},
            "required": [*_FLIGHT, seats_key],
            "additionalProperties": False,
        },
    }


SEARCH_OUTPUT = _flights("available_seats", _per_cabin({"type": "integer", "minimum": 0}))
FLAGS_OUTPUT = _flights("seat_flags", SEAT_FLAGS)

_PERSON = {
    "type": "object",
    "properties": {"first_name": {"type": "string"}, "last_name": {"type": "string"}, "dob": {"type": "string"}},
    "required": ["first_name", "last_name", "dob"],
}
USER_OUTPUT = {
    "type": "object",
    "properties": {
        "user_id": {"type": "string"},
        "name": {"type": "object", "properties": {"first_name": {"type": "string"}, "last_name": {"type": "string"}}},
        "dob": {"type": "string"},
        "payment_methods": {"type": "object", "additionalProperties": {
            "type": "object", "properties": {"source": {"type": "string"}, "id": {"type": "string"}},
            "required": ["source", "id"],
        }},
        "saved_passengers": {"type": "array", "items": _PERSON},
        "reservations": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["user_id", "name", "dob", "payment_methods", "saved_passengers", "reservations"],
}
RESERVATION_OUTPUT = {
    "type": "object",
    "properties": {
        "reservation_id": {"type": "string"},
        "user_id": {"type": "string"},
        "origin": {"type": "string"},
        "destination": {"type": "string"},
        "flight_type": {"type": "string"},
        "cabin": {"type": "string"},
        "flights": {"type": "array", "items": {
            "type": "object",
            "properties": {"flight_number": {"type": "string"}, "date": {"type": "string"},
                           "price": {"type": "integer"}},
            "required": ["flight_number", "date", "price"],
        }},
        "passengers": {"type": "array", "items": _PERSON},
        "payment_history": {"type": "array", "items": {
            "type": "object", "properties": {"payment_id": {"type": "string"}, "amount": {"type": "number"}},
            "required": ["payment_id", "amount"],
        }},
        "total_baggages": {"type": "integer"},
        "nonfree_baggages": {"type": "integer"},
        "insurance": {"type": "string"},
    },
    "required": ["reservation_id", "user_id", "flights", "passengers", "payment_history"],
}
BOOKING_ARGS = {
    "type": "object",
    "properties": {
        "user_id": {"type": "string"},
        "origin": {"type": "string"},
        "destination": {"type": "string"},
        "flight_type": {"type": "string", "enum": ["one_way", "round_trip"]},
        "cabin": {"type": "string", "enum": list(CABINS)},
        "flights": {"type": "array", "items": {
            "type": "object",
            "properties": {"flight_number": {"type": "string"}, "date": {"type": "string"}},
            "required": ["flight_number", "date"],
        }},
        "passengers": {"type": "array", "items": _PERSON},
        "payment_methods": {"type": "array", "items": {
            "type": "object", "properties": {"payment_id": {"type": "string"}, "amount": {"type": "number"}},
            "required": ["payment_id", "amount"],
        }},
        "total_baggages": {"type": "integer"},
        "nonfree_baggages": {"type": "integer"},
        "insurance": {"type": "string", "enum": ["yes", "no"]},
    },
    "required": ["user_id", "origin", "destination", "flight_type", "cabin", "flights", "passengers",
                 "payment_methods", "total_baggages", "nonfree_baggages", "insurance"],
}


# ============================================================
# The results as @observed declares them (views and handles)
# ============================================================

def _volatile(schema: dict[str, Any]) -> dict[str, Any]:
    return {**schema, "volatile": True}


# The search: rows keyed by flight number, the free seats volatile (they
# move with every booking, so a call without observe does not show them).
SEARCH_RETURNS = {
    **SEARCH_OUTPUT,
    "key": "flight_number",
    "items": {
        **SEARCH_OUTPUT["items"],
        "properties": {
            **SEARCH_OUTPUT["items"]["properties"],
            "available_seats": _volatile(SEARCH_OUTPUT["items"]["properties"]["available_seats"]),
        },
    },
}
# The booking: the reservation it made (or {"error": ...}), whose fare and
# charge echo the fare it read, volatile too.
_FLIGHTS = RESERVATION_OUTPUT["properties"]["flights"]
_PAYMENTS = RESERVATION_OUTPUT["properties"]["payment_history"]
BOOKING_RETURNS = {
    **RESERVATION_OUTPUT,
    "properties": {
        **RESERVATION_OUTPUT["properties"],
        "flights": {**_FLIGHTS, "items": {
            **_FLIGHTS["items"],
            "properties": {**_FLIGHTS["items"]["properties"], "price": _volatile(_FLIGHTS["items"]["properties"]["price"])},
        }},
        "payment_history": {**_PAYMENTS, "items": {
            **_PAYMENTS["items"],
            "properties": {
                **_PAYMENTS["items"]["properties"], "amount": _volatile(_PAYMENTS["items"]["properties"]["amount"]),
            },
        }},
        "error": {"type": "string"},
    },
}


# ============================================================
# The projection
# ============================================================

def flags(count: int) -> dict[str, bool]:
    """Whether a cabin with count free seats has seats for each party size."""

    return {f"for_{n}": count >= n for n in PARTY_SIZES}


def seat_flags(flight: dict[str, Any]) -> dict[str, Any]:
    """A flight with its seat counts replaced by flags; every other field kept."""

    rest = {k: v for k, v in flight.items() if k != "available_seats"}
    return {**rest, "seat_flags": {cabin: flags(n) for cabin, n in flight["available_seats"].items()}}


# ============================================================
# The tools and the variants
# ============================================================

def _late(name: str) -> Callable[..., Any]:
    """task8_common's function of that name, looked up when the tool runs."""

    def call(session: Any, **args: Any) -> Any:
        return getattr(common, name)(session, **args)

    call.__name__ = name
    return call


USER = ToolSpec(
    name="get_user_details",
    description="Get the details of a user, including their reservations.",
    input_schema={"type": "object", "properties": {"user_id": {"type": "string"}}, "required": ["user_id"]},
    fn=_late("get_user_details"),
    output_schema=USER_OUTPUT,
    read_only=True,
)
RESERVATION = ToolSpec(
    name="get_reservation_details",
    description="Get the details of a reservation.",
    input_schema={"type": "object", "properties": {"reservation_id": {"type": "string"}},
                  "required": ["reservation_id"]},
    fn=_late("get_reservation_details"),
    output_schema=RESERVATION_OUTPUT,
    read_only=True,
)
SEARCH = ToolSpec(
    name="search_direct_flight",
    description=(
        "Search for direct flights between two cities on a specific date. Each flight found has its "
        "fares (prices, per cabin) and its free seats (available_seats, per cabin)."
    ),
    input_schema={
        "type": "object",
        "properties": {"origin": {"type": "string"}, "destination": {"type": "string"}, "date": {"type": "string"}},
        "required": ["origin", "destination", "date"],
    },
    fn=_late("search_direct_flight"),
    output_schema=SEARCH_OUTPUT,
    read_only=True,
)
SEARCH_PREDICATE = derive(
    SEARCH,
    each_item=seat_flags,
    output_schema=FLAGS_OUTPUT,
    description=(
        "Search for direct flights between two cities on a specific date. Each flight found has its "
        "fares (prices, per cabin) and, per cabin, whether seats are free for one passenger and for two "
        "(seat_flags: for_1, for_2)."
    ),
)
BOOK = ToolSpec(
    name="book_reservation",
    description=(
        "Book a reservation. It checks the seats and the fare itself: it fails when the cabin has fewer "
        "free seats than passengers or the payment is not the fare times the passengers."
    ),
    input_schema={
        "type": "object",
        "properties": {"args": BOOKING_ARGS, "request_id": {"type": "string"}, "booking_id": {"type": "string"}},
        "required": ["args", "request_id", "booking_id"],
    },
    fn=_late("book_reservation"),
    output_schema=RESERVATION_OUTPUT,
)

VARIANTS = {
    "raw": Variant("raw", (USER, RESERVATION, SEARCH, BOOK)),
    "predicate": Variant("predicate", (USER, RESERVATION, SEARCH_PREDICATE, BOOK)),
}


# ============================================================
# The adapter: task8_common.TOOLS
# ============================================================

def tool_table(variant: Variant) -> dict[str, Callable[..., Any]]:
    """The variant's tools as task8_common.TOOLS holds them: (session, **args), traced as today."""

    return variant.table(lambda spec: common._traced(spec.name, spec))


def _trace_raw(call: ToolCall) -> None:
    if call.reduced:
        common.trace("tool_raw", name=call.name, raw_digest=call.raw_digest, digest=call.returned_digest)


_installed: dict[str, Any] = {"variant": None, "saved": None, "remove": None}


def install(variant: str) -> None:
    """Point task8_common.TOOLS at the variant's tools in this process (raw or predicate)."""

    if variant not in VARIANTS:
        raise ValueError(f"tool variant {variant!r}: one of {', '.join(VARIANTS)}")
    if _installed["variant"] is not None:
        raise RuntimeError(f"tools already installed: {_installed['variant']}")
    _installed["saved"] = dict(common.TOOLS)
    common.TOOLS.clear()
    common.TOOLS.update(tool_table(VARIANTS[variant]))
    _installed["remove"] = add_listener(_trace_raw)
    _installed["variant"] = variant


def uninstall() -> None:
    if _installed["variant"] is None:
        return
    _installed["remove"]()
    common.TOOLS.clear()
    common.TOOLS.update(_installed["saved"])
    _installed.update(variant=None, saved=None, remove=None)


def installed() -> str | None:
    """The variant installed in this process, if any."""

    return _installed["variant"]
