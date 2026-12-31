"""
Task 8 on the OpenAI Agents SDK: plain, long-ssi and dory of the task 8
benchmark, with each request an SDK agent whose model chooses the tools it
calls.

The data, the four database tools' SQL, the deadline, both checks and the
records are task8_common's, unchanged. The request is not the fixed body
task8_body, but an agent with four function tools, run by the SDK's run
loop. With the scripted model a request is five model calls and four tool
calls, about 4d without conflicts:

    model (lookup_user)      -> get_user_details         no reasoning: not held to d
    model (pick_history)     -> get_reservation_details
    model (search_params)    -> search_direct_flight     the hot read
    model (confirm_booking)  -> book_reservation         the hot write
    model (final_response)   -> the reply

The first model call is the one more than task8_body makes, where code
reads the profile. Here every database read and write of a request is a
tool the model calls, so that with Dory all of them are steps of the run's
workflow. That call only chooses the tool, which a model answers fast, so
it is not made to last d as the four reasoning calls are. A model that
decides not to book replies in its fourth call.

Methods (--variant):

    plain       the program run by the SDK's Runner: each tool call is a
                SERIALIZABLE transaction of its own, committed, and run
                again alone on a serialization failure.
    long-ssi    the whole Runner.run inside one SERIALIZABLE transaction
                (Long-2PL on SQL Server), open through the model calls,
                with the tools' SQL in it; a serialization failure rolls
                it back and the whole run starts again.
    dory        the program as it is, run with dory-openai-agents'
                DoryRunner in place of the SDK's Runner. Each run is then
                one Dory workflow, each model call a compute step and each
                tool call a db step. The model is sent what the tools
                returned, unchanged.
    dory-c2a    dory with views: the four tools declare their results
                (@observed), so a call may say what it reads (observe).
                The model asks the search for its flight only (the
                search's flight_number) and reads its economy fare and whether it has
                seats for 2 and for 1, then writes the charge from the fare.
                A seat change behind those answers is no deviation; a fare
                change is.
    dory-c2     dory-c2a's tools with handles too: the search reads three
                conditions (seats for 2 and for 1, two fares within the
                budget) and binds the fare (bind), unread; the booking's
                charge is an expression on
                that handle ({"$expr": ...}), and the reply names it as
                {{...}}, filled in from V's handles before the commit. A
                fare change that keeps the conditions is no deviation either.
                TASK8_OBSERVING=c2a or c2 (run()'s observing) has plain and
                long-ssi call the same tools that way, the handles in a
                request environment of toolspec's (one for each attempt of
                long-ssi) and the reply filled in by toolspec.render.

The program is written as dory-openai-agents' example is
(examples/refund_agent.py). build(model, engine) makes the agent: its four
tools are each @function_tool and, since they use the database, @db_step,
with their SQL in a transaction of a sessionmaker's, SQLAlchemy's own.
dory_runner(engine, deadline) makes the DoryRunner for the business
database. A request is then one line: Runner.run_sync(agent, input,
context=request) for plain, and for dory runner.run_sync(agent, input,
context=request, workflow_id=...). The marks do nothing in a run of the
SDK's own Runner, and with Dory the tools' sessions run in Dory's
transaction. Two things the tools have beside the example's: a retry
(@retried), since the program run by the SDK's Runner must run a
transaction again after a serialization failure (with Dory a
conflict goes to Dory and never reaches it); and they raise their errors
(failure_error_function=None), where the SDK's default hands the model a
message about them.

Both baselines wait before a retry (RETRY_*: 1 ms, times 1.5, up to 2 s,
no jitter) and begin each tool transaction with the request's
deadline (plain on its engine, with_deadline; long-ssi with
enforce_deadline()); Dory has the request's deadline as its
deadline_seconds, and limits that never end a request before it
(dory_settings).

The model: TASK8_LLM real asks the model of TASK8_LLM_* ; anything else
starts dory.FakeLLMServer in this process, which answers from the
conversation alone (fake_answer: the scripted answers of task8_common, as
tool calls). A reasoning call takes at least d (TASK8_REASONING_SECONDS),
and the first call, which reasons about nothing, at least
TASK8_LOOKUP_SECONDS (0 by default: what the model itself takes), within
the request's deadline. Every call is counted and traced where the request
is sent, so a call Dory reuses is not counted.

The Section 7 runs (premise_bench.sampled_model):

    TASK8_SAMPLED_LATENCY=FILE   every call answered by the fake model and
                                 held to a latency drawn from FILE, a
                                 calibration of a real model, by the call's
                                 stage (the first call too), in place of d
                                 and TASK8_LOOKUP_SECONDS; a request draws
                                 the same latencies under every method, and
                                 its record adds model_cost: its calls
                                 priced at their stages' mean tokens (the
                                 fake model's own token counts are not the
                                 real model's); FILE a replay file
                                 (premise_bench.replay_model): each call
                                 draws a real call of its stage and takes
                                 its latency and its answer, the request's
                                 own values put in; with no real call of
                                 the conversation's form the fake model
                                 answers (the call's trace says replay
                                 "scripted")
    TASK8_LLM=real               a calibration: each call's served model,
                                 cached prompt tokens, and whether its answer
                                 agrees with the fake model's answer to the
                                 same request (agreed: the same decision;
                                 exact: the same call), asked of a fake
                                 model server beside it; temperature
                                 TASK8_LLM_TEMPERATURE; with
                                 TASK8_LLM_CALL_CAP=N the process sends at
                                 most N requests to the model, retries
                                 included, and refuses the next; each call's
                                 record keeps the answer (and the fake
                                 model's where it differs), and every
                                 request sent is written whole with its
                                 answer beside the method's output
                                 (<out>.model_exchanges.jsonl.gz; the call's
                                 exchanges name its lines)
    TASK8_EARLY_VALIDATION=MODE  Dory's early_validation (off, observe or
                                 repair); unset: Dory's default,
                                 repair

and one more method, long-cache: long-ssi with its model behind a cache of
whole requests, one cache a request (Long-OCC + Cache on SQL Server's
memory-optimized tables): a retry whose model request is unchanged gets the
earlier answer with no model call and no latency; its records count the
hits (cache_hits, by stage).

A run (run()) resets the business database, runs the manifest in
task8_common.run_workers and returns the records with the run's facts and
each workflow's status: Dory's (dory_meta.completion; ERROR for a workflow
that did not commit), or for the baselines how each request ended in this
process. With dory-c2a
and dory-c2 its records carry search_facts, the flight's row of what the
search read, in place of search_seats, and the method's process checks
consistency on those facts (consistency_check). From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m premise_bench.task8_openai_agents --variant dory \\
        --manifest MANIFEST --run-id RUN --out OUT.json
"""

from __future__ import annotations

import asyncio
import contextvars
import dataclasses
import functools
import importlib.metadata
import json
import logging
import math
import os
import re
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable, TypedDict, TypeVar

import sqlalchemy as sa
from agents import (
    Agent,
    FunctionTool,
    Model,
    OpenAIChatCompletionsModel,
    ModelSettings,
    RunContextWrapper,
    RunHooks,
    Runner,
    function_tool,
    set_tracing_disabled,
)
import openai
from agents.function_schema import function_schema
from openai import AsyncOpenAI, DefaultAsyncHttpxClient
from sqlalchemy.orm import Session, sessionmaker

import dory
from dory_openai_agents import DoryRunner, db_step
from dory_openai_agents.observed import inspect as inspect_tool
from dory_openai_agents.observed import observed
from premise_bench import replay_model, sampled_model
from premise_bench import task8_common as common
from premise_bench import task8_tools
from premise_bench.task7_dory_common import DoryEvents, workflow_statuses
from toolspec import OBSERVATION_RULES, render, request_environment

# Each method: how a request runs (plain, long-ssi or dory).
METHODS = {
    "plain": "plain",
    "long-ssi": "long-ssi",
    "long-cache": "long-ssi",
    "dory": "dory",
    "dory-c2a": "dory",
    "dory-c2": "dory",
}
VARIANTS = tuple(METHODS)
# The methods whose tools declare their results (@observed), and how the
# model calls them: views only (c2a), or views and handles (c2).
OBSERVED = {"dory-c2a": "c2a", "dory-c2": "c2"}
# The long transaction with its model behind a cache of whole requests (sampled_model.CachedModel).
CACHED = ("long-cache",)

# A request's model calls, by how many tool results the model has been sent.
STAGES = ("lookup_user", *common.STAGES)
# The most model calls a run of the agent may make (the SDK's max_turns, its default: five more than STAGES);
# task8_openai_agents_history raises it with the calls a task makes.
MAX_TURNS = 10

# The least time of the first call, in which the model only asks for the
# profile: there is nothing to reason about, and a model answers such a call
# fast, so it is not held to d. 0: it takes what the model takes.
LOOKUP_SECONDS = float(os.environ.get("TASK8_LOOKUP_SECONDS", "0"))

# A calibration of a real model to draw each call's latency from, in place
# of d and LOOKUP_SECONDS (module text); unset: d.
SAMPLED_LATENCY = os.environ.get("TASK8_SAMPLED_LATENCY") or None

# Dory's early_validation (off, observe or repair); unset: Dory's default, repair.
EARLY_VALIDATION = os.environ.get("TASK8_EARLY_VALIDATION") or None
# Where a real model's exchanges go: beside the method's output when it runs as a method process (__main__).
EXCHANGES: Path | None = None

# The baselines' wait before a retry, no jitter.
RETRY_INITIAL_SECONDS = 0.001
RETRY_BACKOFF = 1.5
RETRY_MAX_SECONDS = 2.0

# Memory-optimized tables take SERIALIZABLE as a table hint (task8_mssql.py).
ISOLATION = "READ COMMITTED" if common.MSSQL_MEMORY else "SERIALIZABLE"

# On SQL Server, whose SERIALIZABLE is lock-based, Dory's transactions outside
# V hold real locks and can deadlock with each other and with a V, and the
# server's deadlock monitor may take seconds to notice. A transaction outside
# V costs milliseconds to run again, so it gives up a lock wait after this
# long (Dory's default is 2 s) and whoever it stood in the way of goes on.
MSSQL_OUTSIDE_V_LOCK_TIMEOUT_MS = 200
# Dory's attempts to commit a request: its deadline ends it first.
K = 1_000_000

INSTRUCTIONS = """\
You are an airline agent. The customer gives their user ID and asks for a \
booking. Call one tool at a time.

1. Read the customer's profile with get_user_details.
2. When they ask for the same flight as an earlier trip, read that \
reservation with get_reservation_details.
3. Search the direct flights of that route on the date they ask for with \
search_direct_flight.
4. Book that same flight on that date with book_reservation: one-way, \
economy, the customer and the companion they name if two fares fit their \
budget, otherwise only the customer; paid with exactly one certificate that \
covers the total, charged the total; no bags and no insurance. If the flight \
is not offered or has too few seats, do not book.
5. Tell the customer what was booked, or why nothing was."""

_SEARCH_STEP = """\
3. Search the direct flights of that route on the date they ask for with \
search_direct_flight."""
# With views (dory-c2a) and with handles too (dory-c2): how to search and pay.
C2A_INSTRUCTIONS = INSTRUCTIONS.replace(_SEARCH_STEP, """\
3. Search the direct flights of that route on the date they ask for with \
search_direct_flight: ask for that flight only (flight_number), and observe \
only its economy fare and whether it has economy seats for 2 and for 1.""") + "\n\n" + OBSERVATION_RULES
# dory-c2's steps say which call uses observe and bind, and how: a real
# model (gpt-4o, 2026-12-19) given only the rules below applied them to the
# profile and the earlier reservation too, bound what it had to read, and
# wrote expressions the grammar does not have; the calls are the ones the
# fake model makes (fake_answer: observed_search, c2_proposal, BOOKED,
# observed_reply).
C2_INSTRUCTIONS = """\
You are an airline agent. The customer gives their user ID and asks for a \
booking. Call one tool at a time: four tool calls at most, then your answer.

1. Read the customer's profile with get_user_details, with observe null and \
bind null: you need its reservation IDs, name, date of birth and \
certificates as they are.
2. When they ask for the same flight as an earlier trip, read that \
reservation with get_reservation_details, with observe null and bind null.
3. Search that flight on the date they ask for with search_direct_flight: \
the route and date of the request and the earlier trip's flight_number. \
Observe only whether it has economy seats for 2 and for 1 and whether two \
economy fares fit the budget, exactly so (500 being their budget): \
[{"name": "seats_for_2", "expr": "available_seats.economy >= 2"}, \
{"name": "seats_for_1", "expr": "available_seats.economy >= 1"}, \
{"name": "two_fares_fit", "expr": "prices.economy * 2 <= 500"}]; and bind its \
economy fare: [{"name": "fare", "path": "prices.economy"}]. The result shows \
the fare's handle, such as {"$ref": "fare_3_HAT271"}, in its place.
4. Book that same flight on that date with book_reservation: one-way, \
economy, the customer and the companion they name if two_fares_fit, \
otherwise only the customer; paid with exactly one certificate (its \
payment_id), the amount an expression on the fare's handle: \
{"$expr": "fare_3_HAT271 * 2"} for two passengers, {"$ref": "fare_3_HAT271"} \
for one; no bags and no insurance; observe [{"name": "booked", "expr": \
"error == null"}]. If the flight is not offered or has too few seats \
(seats_for_2, or seats_for_1 for one passenger, false), do not book.
5. Tell the customer what was booked, or why nothing was. Write the charge \
as ${{fare_3_HAT271 * 2}} (or ${{fare_3_HAT271}} for one passenger) with the \
handle the search returned, never as a number: it is filled in before the \
customer gets it.

Use observe and bind only in steps 3 and 4. Expressions have no functions \
and no list indexes.""" + "\n\n" + OBSERVATION_RULES
# How the fake model tells dory-c2 from dory-c2a: the words only c2's has.
C2_MARK = "bind its economy fare"
assert C2_MARK in C2_INSTRUCTIONS and C2_MARK not in C2A_INSTRUCTIONS
assert INSTRUCTIONS not in (C2A_INSTRUCTIONS, C2_INSTRUCTIONS)


# ============================================================
# The agent and its tools
# ============================================================

class Flight(TypedDict):
    flight_number: str
    date: str


class Passenger(TypedDict):
    first_name: str
    last_name: str
    dob: str


class Payment(TypedDict):
    payment_id: str
    amount: float


def dump(value: Any) -> str:
    """A tool's result as the model gets it: JSON, keys sorted."""

    return json.dumps(value, sort_keys=True)


_F = TypeVar("_F", bound=Callable[..., str])


def retried(function: _F) -> _F:
    """
    The tool's transaction again, alone, after a serialization failure,
    after a wait (RETRY_*): what the program does for itself when the
    SDK's Runner runs it. Every try is counted. With Dory a conflict goes
    to Dory and never reaches this loop.
    """

    @functools.wraps(function)
    def tool(*args: Any, **kwargs: Any) -> str:
        delay = RETRY_INITIAL_SECONDS
        while True:
            common.count_tool_attempt(function.__name__)
            try:
                return function(*args, **kwargs)
            except Exception as e:
                if common.sqlstate(e) not in common.RETRYABLE:
                    raise
            delay = backoff(delay)

    return tool  # type: ignore[return-value]


def lock_flights(session: Any, flights: list[Flight]) -> None:
    """
    On PostgreSQL, lock the rows a booking is going to update. It has to be
    the transaction's first statement: a SERIALIZABLE transaction reads as of
    that one, and the booking's UPDATE fails (40001) when the row has changed
    since, which the hot date's row does hundreds of times a second in the
    hybrid runs. Locked first, it does not change until the transaction ends.
    SQL Server needs none: its searches read under update locks, or its
    tables have no locks.
    """
    if common.MSSQL:
        return
    for flight in flights:
        session.execute(
            sa.text("SELECT 1 FROM flight_dates WHERE flight_number = :flight_number AND date = :date FOR UPDATE"),
            {"flight_number": flight["flight_number"], "date": flight["date"]},
        )


def build(model: Model, engine: sa.Engine, observing: str | None = None) -> Agent[dict[str, Any]]:
    """
    The agent: the model reads, searches and books with four tools, each a
    transaction of its own on the business database (task8_common's SQL).
    The run's context is the request. With observing (c2a or c2) the four
    tools declare their results (@observed, task8_tools' schemas: the
    search's free seats and the booking's echoed fare volatile, hidden from
    a call without observe), the agent has the inspect tool, and its instructions say how to search and pay
    that way.
    """
    Session = sessionmaker(engine)

    def declared(returns: dict[str, Any], read_only: bool = False) -> Callable[[_F], _F]:
        if observing is None:
            return lambda function: function
        return observed(returns=returns, read_only=read_only)  # type: ignore[return-value]

    # failure_error_function=None: a tool's error ends the run, where the
    # SDK's default hands the model a message about it.
    @function_tool(failure_error_function=None)
    @db_step
    @declared(task8_tools.USER_OUTPUT, read_only=True)
    @retried
    def get_user_details(user_id: str) -> str:
        """The customer's profile: name, date of birth, payment methods and reservation IDs."""
        with Session.begin() as session:
            return dump(common.TOOLS["get_user_details"](session, user_id=user_id))

    @function_tool(failure_error_function=None)
    @db_step
    @declared(task8_tools.RESERVATION_OUTPUT, read_only=True)
    @retried
    def get_reservation_details(reservation_id: str) -> str:
        """A reservation: its flights, passengers and payment."""
        with Session.begin() as session:
            return dump(common.TOOLS["get_reservation_details"](session, reservation_id=reservation_id))

    @function_tool(failure_error_function=None)
    @db_step
    @declared(task8_tools.SEARCH_RETURNS, read_only=True)
    @retried
    def search_direct_flight(origin: str, destination: str, date: str, flight_number: str | None = None) -> str:
        """The direct flights from origin to destination on a date (YYYY-MM-DD), with seats and prices;
        with a flight number, only that flight."""
        with Session.begin() as session:
            return dump(common.TOOLS["search_direct_flight"](
                session, origin=origin, destination=destination, date=date, flight_number=flight_number,
            ))

    @function_tool(failure_error_function=None)
    @db_step
    @declared(task8_tools.BOOKING_RETURNS)
    @retried
    def book_reservation(
        request: RunContextWrapper[dict[str, Any]],
        user_id: str,
        origin: str,
        destination: str,
        flight_type: str,
        cabin: str,
        flights: list[Flight],
        passengers: list[Passenger],
        payment_methods: list[Payment],
        total_baggages: int,
        nonfree_baggages: int,
        insurance: str,
    ) -> str:
        """Book a reservation. Returns it, or {"error": ...} when it cannot be booked."""
        args = {
            "user_id": user_id,
            "origin": origin,
            "destination": destination,
            "flight_type": flight_type,
            "cabin": cabin,
            "flights": [dict(flight) for flight in flights],
            "passengers": [dict(passenger) for passenger in passengers],
            "payment_methods": [dict(payment) for payment in payment_methods],
            "total_baggages": total_baggages,
            "nonfree_baggages": nonfree_baggages,
            "insurance": insurance,
        }
        try:
            with Session.begin() as session:
                lock_flights(session, flights)
                return dump(common.TOOLS["book_reservation"](
                    session, args=args,
                    request_id=request.context["request_id"], booking_id=request.context["new_booking_id"],
                ))
        except common.BookingRejected as e:  # raised before the booking writes anything
            return dump({"error": str(e)})

    tools: list[Any] = [get_user_details, get_reservation_details, search_direct_flight, book_reservation]
    if observing is not None:
        return Agent(
            name="task8",
            instructions=C2_INSTRUCTIONS if observing == "c2" else C2A_INSTRUCTIONS,
            model=model,
            tools=[*tools, inspect_tool],
            model_settings=model_settings(),
        )
    return Agent(
        name="task8",
        instructions=INSTRUCTIONS,
        model=model,
        tools=tools,
        model_settings=model_settings(),
    )


def model_settings() -> ModelSettings:
    """A real model's temperature (TASK8_LLM_TEMPERATURE); the SDK's defaults for the fake one."""

    if common.LLM.backend == "real" and common.LLM.temperature is not None:
        return ModelSettings(temperature=common.LLM.temperature)
    return ModelSettings()


class Hooks(RunHooks[Any]):
    """The run's hooks: task8_common's test seam after the search, where task8_body has it. Workflow code."""

    async def on_tool_end(self, context: Any, agent: Any, tool: Any, result: Any) -> None:
        if tool.name == "search_direct_flight":
            common.inject("after_search")


HOOKS = Hooks()


# ============================================================
# The model
# ============================================================

def request_input(req: dict[str, Any]) -> str:
    """What the customer says: who they are, then task 8's request."""

    return f"My user ID is {req['customer_id']}. {req['request_text']}"


def tool_results(items: list[Any]) -> int:
    """How many tool results a model input holds."""

    return sum(1 for item in items if isinstance(item, dict) and item.get("type") == "function_call_output")


# dory-c2a and dory-c2: what the booking's call reads of its result.
BOOKED = [{"name": "booked", "expr": "error == null"}]


def observing_of(request: dory.ChatRequest) -> str | None:
    """With the inspect tool offered, the agent's tools declare their
    results: c2 when the instructions say to bind the fare, else c2a."""

    offered = {tool.get("function", {}).get("name") for tool in request.body.get("tools") or []}
    if "inspect" not in offered:
        return None
    system = " ".join(str(m.get("content")) for m in request.messages if m.get("role") == "system")
    return "c2" if C2_MARK in system else "c2a"


def observed_search(observing: str, seen: dict[str, Any]) -> dict[str, Any]:
    """
    The search as dory-c2a and dory-c2 call it: only the flight of the
    earlier trip (the search's flight_number); c2a reads its economy fare and whether it has
    seats for 2 and for 1, the facts task8_common.decide decides on; c2
    reads three conditions instead, seats for 2 and for 1 and two fares
    within the budget, and binds the fare.
    """

    params = seen["params"]
    seats = [
        {"name": "seats_for_2", "expr": "available_seats.economy >= 2"},
        {"name": "seats_for_1", "expr": "available_seats.economy >= 1"},
    ]
    call: dict[str, Any] = {
        "origin": params["origin"],
        "destination": params["destination"],
        "date": params["date"],
        "flight_number": params["flight_number"],
    }
    if observing == "c2a":
        return {**call, "observe": [{"name": "price", "expr": "prices.economy"}, *seats]}
    budget = common.requested_budget(seen["request"])
    return {
        **call,
        "observe": [*seats, {"name": "two_fares_fit", "expr": f"prices.economy * 2 <= {budget}"}],
        "bind": [{"name": "fare", "path": "prices.economy"}],
    }


def c2_proposal(seen: dict[str, Any]) -> dict[str, Any]:
    """
    dory-c2's decision, from the search's three conditions and the fare's
    handle, without the fare: task8_common.decide's rule (two passengers
    when two fares fit the budget, else the customer alone; seats for them),
    paid with the largest certificate, the charge an expression on the
    handle. Task 8's certificate is as large as the budget, so it covers
    any total within the budget; a fare that no certificate covers is
    refused by the booking tool itself ("not enough balance"), where decide
    refuses it before booking.
    """

    text, user, params, row = seen["request"], seen["user"], seen["params"], seen["search"]
    if row is None:
        return {"action": "none", "reason": f"{params['flight_number']} is not offered on {params['date']}"}
    count = 2 if row["two_fares_fit"] else 1
    if not row["seats_for_2" if count == 2 else "seats_for_1"]:
        return {"action": "none", "reason": f"not enough seats on {params['flight_number']} on {params['date']}"}
    certificates = sorted(
        (method["amount"], method_id)
        for method_id, method in user["payment_methods"].items()
        if method["source"] == "certificate"
    )
    fare = row["fare"]["$ref"]
    person = {"first_name": user["name"]["first_name"], "last_name": user["name"]["last_name"], "dob": user["dob"]}
    return {
        "action": "book",
        "args": {
            "user_id": user["user_id"],
            "origin": params["origin"],
            "destination": params["destination"],
            "flight_type": "one_way",
            "cabin": "economy",
            "flights": [{"flight_number": params["flight_number"], "date": params["date"]}],
            "passengers": [person, common.requested_companion(text)][:count],
            "payment_methods": [{
                "payment_id": certificates[-1][1],
                "amount": {"$ref": fare} if count == 1 else {"$expr": f"{fare} * 2"},
            }],
            "total_baggages": 0,
            "nonfree_baggages": 0,
            "insurance": "no",
        },
    }


def observed_reply(proposal: dict[str, Any], booked: dict[str, Any]) -> str:
    """
    The reply of dory-c2a and dory-c2, from the booking's call and what it
    read of the result, only whether it booked: c2's charge is {{the
    payment's expression}}, filled in from the handles before the customer
    gets it.
    """

    if not booked.get("booked"):
        return "Sorry, I could not book this trip."
    args = proposal["args"]
    flight = args["flights"][0]
    names = " and ".join(f"{p['first_name']} {p['last_name']}" for p in args["passengers"])
    payment = args["payment_methods"][0]
    amount = payment["amount"]
    if isinstance(amount, dict):
        amount = "{{" + (amount.get("$expr") or amount["$ref"]) + "}}"
    return (
        f"I booked {flight['flight_number']} from {args['origin']} to {args['destination']} "
        f"on {flight['date']} for {names}. Your certificate {payment['payment_id']} was charged ${amount}."
    )


def fake_answer(request: dory.ChatRequest) -> str | dory.ChatReply:
    """
    dory.FakeLLMServer's answer: it reads the conversation, as a model
    would, and answers what task8_common's scripted answers say, as the
    next tool call or as the reply. Offered the inspect tool (dory-c2a,
    dory-c2) it calls the search and the booking with views and handles.
    """

    observing = observing_of(request)
    said = request.last("user")
    user_id, _, text = said.removeprefix("My user ID is ").partition(". ")
    results = [str(m.get("content")) for m in request.messages if m.get("role") == "tool"]

    def call(name: str, arguments: dict[str, Any]) -> dory.ChatReply:
        return dory.ChatReply(tool_calls=(dory.ToolCallReply(name, arguments),))

    history: list[list[Any]] = [["request", text]]
    if not results:
        return call("get_user_details", {"user_id": user_id})
    history.append(["user", json.loads(results[0])])
    pick = common.scripted_answer("pick_history", history)
    history.append(["pick", pick])
    if len(results) == 1:
        return call("get_reservation_details", {"reservation_id": pick["reservation_id"]})
    history.append(["past", json.loads(results[1])])
    params = common.scripted_answer("search_params", history)
    history.append(["params", params])
    if len(results) == 2:
        if observing is not None:
            return call("search_direct_flight", observed_search(observing, dict(history)))
        return call("search_direct_flight", {k: params[k] for k in ("origin", "destination", "date")})
    if observing is not None:
        # The flight's row of what the search read, or None when it is not offered.
        found = json.loads(results[2])
        rows = found if isinstance(found, list) else []
        history.append(["search", next((r for r in rows if r.get("flight_number") == params["flight_number"]), None)])
        proposal = c2_proposal(dict(history)) if observing == "c2" else common.scripted_answer("confirm_booking", history)
        if len(results) == 3:
            if proposal["action"] == "book":
                return call("book_reservation", {**proposal["args"], "observe": BOOKED})
            return f"Sorry, I could not book this trip: {proposal['reason']}."
        return observed_reply(proposal, json.loads(results[3]))
    history.append(["search", json.loads(results[2])])
    proposal = common.scripted_answer("confirm_booking", history)
    history.append(["proposal", proposal])
    if len(results) == 3:
        if proposal["action"] == "book":
            return call("book_reservation", proposal["args"])
        return str(common.scripted_answer("final_response", history)["text"])
    booked = json.loads(results[3])
    if isinstance(booked, dict) and "error" in booked:
        history.append(["booking_error", booked["error"]])
    else:
        history.append(["booking", booked])
    return str(common.scripted_answer("final_response", history)["text"])


class TimedModel(Model):
    """
    The model as a request calls it: counted and traced per call (the
    stage by the tool results it is sent), at least d long (the first call,
    which only chooses the tool: LOOKUP_SECONDS), and never past the
    request's deadline. A connection error, 429 or 5xx is tried again
    as task8_common's model_completion does: up to LLM.max_retries times,
    1, 2, 4 ... s apart (at most 30), within the deadline. Inside Dory's
    model step, so a call Dory reuses does not come here. One object for
    the agent, whatever worker thread calls it: each call goes to the
    calling thread's own client (Models). With a sampler the least time is
    the latency it draws for the stage (sampled_seconds), the first call's
    too; with a real model the call's trace adds its served model, its
    cached prompt tokens and whether the fake model answers the same
    request the same way (agreed, exact). With a replay the fake model's
    answer is replaced by a real call's (replay_model), whose latency is
    the least time; the trace says which (replay).
    """

    def __init__(self, models: Models, sampler: sampled_model.Sampler | None = None,
                 replay: replay_model.Replay | None = None) -> None:
        self.models = models
        self.model = models.name
        self.sampler = sampler
        self.replay = replay

    async def get_response(self, system_instructions: Any, input: Any, *args: Any, **kwargs: Any) -> Any:
        count = tool_results(input) if isinstance(input, list) else 0
        stage = STAGES[min(count, len(STAGES) - 1)]
        common.count_execution(stage)
        started = time.monotonic()
        usage: dict[str, Any] = {"retries": 0, "model_seconds": 0.0}
        least = LOOKUP_SECONDS if stage == "lookup_user" else common.REASONING_SECONDS
        if self.sampler is not None:
            least, n = self.sampler.draw(str(common._current_request.get()), stage)
            usage.update(sampled_seconds=least, sampled_n=n)
        noted = sampled_model.note(request=str(common._current_request.get()), stage=stage)
        served = noted.__enter__()
        try:
            while True:
                left = common.time_remaining()
                if left is not None and left <= 0:
                    raise common.DeadlineExceeded(f"request deadline passed {-left:.3f} s ago")
                sent = time.monotonic()
                try:
                    response = await asyncio.wait_for(
                        self.models.model().get_response(system_instructions, input, *args, **kwargs), left
                    )
                except asyncio.TimeoutError:
                    raise common.DeadlineExceeded("request deadline reached while reasoning") from None
                except (openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError) as e:
                    usage["model_seconds"] = round(usage["model_seconds"] + time.monotonic() - sent, 6)
                    usage["error"] = type(e).__name__
                    if usage["retries"] >= common.LLM.max_retries:
                        raise
                    usage["retries"] += 1
                    wait = min(2.0 ** (usage["retries"] - 1), 30.0)
                    left = common.time_remaining()
                    if left is not None and left < wait:
                        await asyncio.sleep(max(left, 0.0))
                        raise common.DeadlineExceeded("request deadline reached while reasoning") from None
                    await asyncio.sleep(wait)
                    continue
                break
            model_seconds = round(usage["model_seconds"] + time.monotonic() - sent, 6)
            if self.replay is not None:
                request = str(common._current_request.get())
                picked = self.replay.pick(request, stage, replay_model.conversation_of_items(input),
                                          sampled_model.answer_record(response.output))
                if picked is None:  # no real call of this form: the fake model's answer
                    least, n = self.replay.draw(request, stage)
                    usage.update(sampled_seconds=least, sampled_n=n, replay="scripted")
                else:
                    least = picked.seconds
                    usage.update(sampled_seconds=least, sampled_n=picked.n, replay=picked.note())
                    response = replay_model.response(picked.answer, picked.tokens)
            usage.pop("error", None)
            usage.update(model_seconds=model_seconds, **sampled_model.usage_of(response))
            if served.get("served_model"):
                usage["served_model"] = served["served_model"]
            if self.models.real:
                usage["answer"] = sampled_model.answer_record(response.output)
                usage.update(await self.models.compare(response, system_instructions, input, *args, **kwargs))
            rest = least - (time.monotonic() - started)
            if rest > 0:
                left = common.time_remaining()
                if left is not None and left < rest:
                    await asyncio.sleep(max(left, 0.0))
                    raise common.DeadlineExceeded("request deadline reached while reasoning")
                await asyncio.sleep(rest)
            return response
        except BaseException as e:
            usage.setdefault("error", type(e).__name__)
            raise
        finally:
            noted.__exit__(None, None, None)
            if self.models.real and "connect_seconds" in served:
                usage["connect_seconds"] = served["connect_seconds"]  # of model_seconds, opening the connection
            if served.get("exchanges"):
                usage["exchanges"] = served["exchanges"]  # the lines of the run's exchanges file
            common.trace(
                "reason", stage=stage, start=common._since_release(started),
                seconds=round(time.monotonic() - started, 6), **usage,
            )

    def stream_response(self, *args: Any, **kwargs: Any) -> Any:
        return self.models.model().stream_response(*args, **kwargs)


class Models:
    """
    The run's model clients: one per worker thread, since a client lives
    on one event loop. The clients of `workers` threads are made here,
    before the workers are released, as task8_common makes its one client;
    a thread takes one at its first call. The client itself never retries:
    TimedModel does, within the request's deadline. With a real model the
    fake model server runs beside it, and each call's request is also sent
    there, to compare the answers (compare); every request sent to the
    real model is written whole with its answer to EXCHANGES, when set.
    """

    def __init__(self, workers: int = 0) -> None:
        self.real = common.LLM.backend == "real"
        # A real model's calls stop at TASK8_LLM_CALL_CAP (the run's approved count), when it is set.
        self.cap = sampled_model.Cap.from_env("TASK8_LLM_CALL_CAP") if self.real else None
        self.exchanges = sampled_model.Exchanges(EXCHANGES) if self.real and EXCHANGES is not None else None
        # The fake model: the run's model, or with a real one the answers it is compared with.
        self.server = dory.FakeLLMServer(fake_answer, latency_seconds=(0.0, 0.0)).start()
        self.name = common.LLM.model or common.FAKE_MODEL
        self._local = threading.local()
        self._lock = threading.Lock()
        self._made = [self._make() for _ in range(workers)]

    def _fake(self) -> Model:
        # Reached directly, whatever proxy the environment names.
        client = AsyncOpenAI(
            base_url=self.server.base_url, api_key="fake", timeout=common.LLM.timeout,
            max_retries=0, http_client=DefaultAsyncHttpxClient(trust_env=False),
        )
        return OpenAIChatCompletionsModel(model=self.name, openai_client=client)

    def _make(self) -> Model:
        if not self.real:
            return self._fake()
        client = AsyncOpenAI(
            base_url=common.LLM.base_url, api_key=common.LLM.api_key or "unused",
            timeout=common.LLM.timeout, max_retries=0,
            http_client=sampled_model.http_client(self.cap, self.exchanges),
        )
        return OpenAIChatCompletionsModel(model=self.name, openai_client=client)

    async def compare(self, response: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Whether the fake model answers the request as the real one did: agreed, exact."""

        shadow = getattr(self._local, "shadow", None)
        if shadow is None:
            shadow = self._local.shadow = self._fake()
        try:
            scripted = await shadow.get_response(*args, **kwargs)
        except Exception as e:  # a conversation the fake model cannot follow
            return {"agreed": False, "exact": False, "shadow_error": type(e).__name__}
        agreed, exact = sampled_model.agreement(
            sampled_model.answer(response.output), sampled_model.answer(scripted.output)
        )
        # The fake model's answer beside the real one where they differ.
        return {"agreed": agreed, "exact": exact,
                **({} if exact else {"scripted": sampled_model.answer_record(scripted.output)})}

    def model(self) -> Model:
        found = getattr(self._local, "model", None)
        if found is None:
            with self._lock:
                found = self._made.pop() if self._made else None
            found = self._local.model = found or self._make()
        return found

    def stop(self) -> None:
        if self.server is not None:
            self.server.stop()
        if self.exchanges is not None:
            self.exchanges.close()


# ============================================================
# A request's result, from the items of its run
# ============================================================

def result_of(
    req: dict[str, Any], items: list[Any], reply: Any, observing: str | None = None
) -> dict[str, Any]:
    """
    task8_body's result from an agent run's items (the tool calls and
    their results, as input items) and its final output: the outcome, the
    booking, the reply and search_seats, the target's economy seats the
    search returned (with b_oltp also search_price). With observing (dory-c2a, dory-c2) search_facts is the flight's row of
    what the search read, and the booking only its reservation ID (the
    request's new_booking_id, which the booking tool books under; the model
    reads only whether it booked) until run() reads the reservation that
    committed (observed_bookings).
    """

    calls: dict[str, str] = {}
    outputs: dict[str, Any] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "function_call":
            calls[item["call_id"]] = item["name"]
        elif item.get("type") == "function_call_output":
            outputs[calls.get(item["call_id"], "")] = json.loads(item["output"])
    result: dict[str, Any] = {
        "request_id": req["request_id"],
        "outcome": None,
        "booking": None,
        "reply": None if reply is None else str(reply),
        "search_seats": None,
        **({"search_price": None} if common.RECORD_SEARCH_PRICE else {}),
        "detail": None,
    }
    past, found = outputs.get("get_reservation_details"), outputs.get("search_direct_flight")
    if observing is not None:
        return observed_result(result, past, found, outputs.get("book_reservation"), req["new_booking_id"])
    if past is None or found is None:
        result.update(outcome="agent_error", detail="the run ended before the search")
        return result
    wanted = past["flights"][0]["flight_number"]
    target = next((flight for flight in found if flight["flight_number"] == wanted), None)
    if target is not None:
        result["search_seats"] = target["available_seats"]["economy"]
        if common.RECORD_SEARCH_PRICE:
            result["search_price"] = target["prices"]["economy"]
    booked = outputs.get("book_reservation")
    if booked is None:
        result.update(outcome="rejected", detail=result["reply"])
    elif isinstance(booked, dict) and "error" in booked:
        result.update(outcome="rejected", detail=booked["error"])
    else:
        result.update(outcome="booked", booking=booked)
    return result


def observed_result(
    result: dict[str, Any], past: Any, found: Any, booked: Any, booking_id: str
) -> dict[str, Any]:
    """result_of for dory-c2a and dory-c2: what the calls read."""

    if past is None or found is None:
        result.update(outcome="agent_error", detail="the run ended before the search")
        return result
    wanted = past["flights"][0]["flight_number"]
    rows = found if isinstance(found, list) else []
    facts = next((row for row in rows if row.get("flight_number") == wanted), None)
    result["search_facts"] = facts
    if common.RECORD_SEARCH_PRICE:
        result["search_price"] = facts.get("price") if isinstance(facts, dict) else None
    if booked is None:
        result.update(outcome="rejected", detail=result["reply"])
    elif not booked.get("booked"):
        result.update(outcome="rejected", detail=result["reply"])
    else:
        result.update(outcome="booked", booking={"reservation_id": booking_id})
    return result


def observed_bookings(engine: sa.Engine, records: list[dict[str, Any]]) -> None:
    """The reservations the booked requests of dory-c2a and dory-c2 made,
    read after the run (the model read only their IDs)."""

    with Session(engine) as session, session.begin():
        for record in records:
            if record["outcome"] == "booked" and isinstance(record.get("booking"), dict):
                record["booking"] = common.TOOLS["get_reservation_details"](
                    session, reservation_id=record["booking"]["reservation_id"]
                )


_counts_check = common.consistency_check


def amount_text(value: Any) -> str:
    """An amount as a reply writes it: 348, or 348.5."""

    number = float(value)
    return str(int(number)) if number.is_integer() else str(number)


def names_amount(reply: str, value: Any) -> bool:
    """Whether a reply names this amount, as $348 or $348.5: the whole
    number, so $34 is not found in $348, nor $348 in $348.5."""

    return re.search(r"\$" + re.escape(amount_text(value)) + r"(?![0-9]|\.[0-9])", reply) is not None


def observed_check(database: str, results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    consistency_check for dory-c2a and dory-c2: a booked request is
    inconsistent when what its search read does not hold for the booking
    that committed. seats_for_2 and seats_for_1 must be what the audit's
    seats_before gives (the count the booking read before it took the
    seats); c2a's fare must be the fare charged (the charge over the
    passengers); c2's two_fares_fit must be what that fare gives against
    the budget; and the reply must name the charge.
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
        facts = r.get("search_facts") if isinstance(r.get("search_facts"), dict) else {}
        wrong = []
        if before is None or charge is None:
            wrong.append("no audit row")
        else:
            fare = charge / passengers
            if (facts.get("seats_for_2"), facts.get("seats_for_1")) != (before >= 2, before >= 1):
                wrong.append("seats")
            if r.get("observing") == "c2a" and facts.get("price") != fare:
                wrong.append("fare")
            if r.get("observing") == "c2" and facts.get("two_fares_fit") != (2 * fare <= common.BUDGET):
                wrong.append("conditions")
            if not names_amount(str(r.get("reply")), charge):
                wrong.append("reply")
        if wrong:
            found.append({
                "request_id": r["request_id"],
                "wrong": wrong,
                "search_facts": r.get("search_facts"),
                "seats_before": before,
                "charge": None if charge is None else float(charge),
                "reply": r.get("reply"),
            })
    return found


def consistency_check(database: str, results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    task8_common.consistency_check, and for the records of dory-c2a and
    dory-c2 (what the calls read) observed_check. The method's process
    uses it in task8_common's place.
    """

    if any(r.get("observing") for r in results):
        return observed_check(database, results)
    return _counts_check(database, results)


def database_error(error: BaseException) -> BaseException | None:
    """The database error behind an error of the run: the SDK wraps a tool's error."""

    seen: set[int] = set()
    e: BaseException | None = error
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        if common.sqlstate(e) is not None:
            return e
        e = e.__cause__ or e.__context__
    return None


def backoff(delay: float) -> float:
    """Wait before a retry, within the deadline; the next wait."""

    common.sleep_within_deadline(delay)
    return min(delay * RETRY_BACKOFF, RETRY_MAX_SECONDS)


def usage_of_request(events: list[dict[str, Any]]) -> dict[str, Any]:
    """
    A request's model calls: task8_common.model_usage (count, model time,
    prompt and completion tokens, retries, errors) with the cached prompt
    tokens, the calls' whole time (a call held to d or a drawn latency
    included) and, in a sampled run, the latencies drawn.
    """

    calls = [e for e in events if e["kind"] == "reason"]
    usage = common.model_usage(events)
    usage["cached_tokens"] = sum(e.get("cached_tokens", 0) for e in calls)
    usage["seconds"] = round(sum(e.get("seconds", 0.0) for e in calls), 6)
    if any("sampled_seconds" in e for e in calls):
        usage["sampled_seconds"] = round(sum(e.get("sampled_seconds", 0.0) for e in calls), 6)
    return usage


def cache_hit(request: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
    """long-cache: a model request answered from the request's cache, traced with its stage."""

    items = args[1] if len(args) > 1 else kwargs.get("input")
    count = tool_results(items) if isinstance(items, list) else 0
    common.trace("cache_hit", stage=STAGES[min(count, len(STAGES) - 1)])


# ============================================================
# plain and dory: the program, run by the SDK's Runner or by a DoryRunner
# ============================================================

class Program:
    """
    A request of the program: its agent (build), run by the SDK's Runner,
    which is plain, or, given a DoryRunner (dory_runner), by that in its
    place, with the request's ID as the workflow's, which is dory. Nothing
    else differs between the two. With observing (the agent's tools declare
    their results) the SDK's Runner runs in a request environment of
    toolspec's, which holds the handles, and the reply's {{...}} are filled
    in from it (toolspec.render); a DoryRunner does both itself.
    """

    def __init__(
        self,
        agent: Agent[dict[str, Any]],
        runner: DoryRunner | None = None,
        workflow_id: Callable[[dict[str, Any]], str] | None = None,
        observing: str | None = None,
    ) -> None:
        self.agent, self.runner, self.workflow_id = agent, runner, workflow_id
        self.observing = observing
        self.started: set[str] = set()  # the workflows run: a request past its deadline before its run has none

    def execute(self, req: dict[str, Any]) -> dict[str, Any]:
        try:
            if self.runner is None or self.workflow_id is None:
                with request_environment() as env:
                    run = Runner.run_sync(
                        self.agent, request_input(req), context=req, hooks=HOOKS, max_turns=MAX_TURNS,
                    )
                reply = render(run.final_output, env.values) if self.observing else run.final_output
            else:
                run = self.dory_run(req)
                reply = run.final_output
        except Exception as e:
            raise database_error(e) or e
        return result_of(req, [item.to_input_item() for item in run.new_items], reply, self.observing)

    def dory_run(self, req: dict[str, Any]) -> Any:
        """
        The request as one Dory workflow, ended at the request's deadline.
        That deadline (common.time_remaining) counts from the request's
        arrival in an open loop, a wait for its turn included, as plain's
        and long-ssi's do; Dory's own deadline_seconds counts from the run's
        start. So a request whose deadline passed before its run starts none,
        and a run still going at the deadline is cancelled there
        (DoryRunner.cancel): it ends at its next step or validate, nothing
        committed, and the request is timed out (DeadlineExceeded).
        """

        left = common.time_remaining()
        if left is not None and left <= 0:
            raise common.DeadlineExceeded(f"request deadline passed {-left:.3f} s ago, before its run")
        workflow_id = self.workflow_id(req)
        self.started.add(workflow_id)
        timer = None
        if left is not None:
            timer = threading.Timer(left, self.cancel_at_deadline, (workflow_id,))
            timer.daemon = True
            timer.start()
        try:
            return self.runner.run_sync(
                self.agent, request_input(req), context=req, hooks=HOOKS, max_turns=MAX_TURNS,
                workflow_id=workflow_id,
            )
        except dory.DoryError as e:
            late = common.time_remaining()
            if getattr(e.reason, "value", e.reason) == "CANCELLED" and late is not None and late <= 0:
                raise common.DeadlineExceeded("request deadline reached: its workflow was cancelled") from e
            raise
        finally:
            if timer is not None:
                timer.cancel()

    def cancel_at_deadline(self, workflow_id: str) -> None:
        """The deadline timer's: cancel the workflow; a finished one stays as it is."""

        try:
            self.runner.cancel(workflow_id)
        except Exception:  # the run then ends at Dory's own deadline, as without the timer
            logging.getLogger(__name__).warning("cancelling %s at its deadline failed", workflow_id, exc_info=True)


def dory_settings(deadline: float) -> dict[str, Any]:
    """Dory's settings for a run, with limits that never end a request before its deadline."""

    return {
        "tenant_id": "task8",
        "engine_kwargs": {"pool_size": common.POOL_SIZE, "max_overflow": 0},
        "deadline_seconds": deadline,
        "K": K,
        "repair_mode": "selective_reuse",
        "skip_read_only": True,
        **({"early_validation": EARLY_VALIDATION} if EARLY_VALIDATION else {}),
        **({"outside_v_lock_timeout_ms": MSSQL_OUTSIDE_V_LOCK_TIMEOUT_MS} if common.MSSQL else {}),
        **common.DORY_EXTRA,  # an installed experiment's settings; none otherwise
    }


def dory_runner(engine: sa.Engine, deadline: float) -> DoryRunner:
    """
    What runs the agent as a Dory workflow: its runner, made once for the
    business database. With the @db_step marks of the four tools it is all
    of the program that knows Dory. Dory's own tables (dory_meta) are made
    at the first run.
    """

    return DoryRunner(engine, **dory_settings(deadline))


def with_deadline(engine: sa.Engine) -> sa.Engine:
    """
    The program's engine for plain: every transaction on it begins as
    task8_common.enforce_deadline begins a tool transaction (DeadlineExceeded when no time is left; else its statements
    are cancelled, 57014, at the request's deadline). The deadline is the
    benchmark's, not the program's, so it is set here and not in the tools.
    With Dory the tools' SQL runs on Dory's connections, not on this engine,
    and Dory holds the deadline itself (deadline_seconds).
    """

    @sa.event.listens_for(engine, "begin")
    def begin(conn: sa.Connection) -> None:
        left = common.time_remaining()
        if left is not None and left <= 0:
            raise common.DeadlineExceeded(f"request deadline passed {-left:.3f} s ago")
        if common.MSSQL:
            # The driver's query timeout, which stays on the pooled
            # connection: set for every transaction, also to none.
            conn.connection.dbapi_connection.timeout = 0 if left is None else max(1, math.ceil(left))
        elif left is not None:
            conn.exec_driver_sql(f"SET LOCAL statement_timeout = {max(1, math.ceil(left * 1000))}")

    return engine


# ============================================================
# long-ssi: the whole run in one transaction
# ============================================================

class Long:
    """
    long-ssi: the program's agent with each tool run in the attempt's
    transaction, in place of a transaction of its own, and the whole run
    inside that transaction. long-cache: the same, the agent's model a
    CachedModel (cache), whose cache of a request is dropped when it ends.
    """

    def __init__(
        self,
        agent: Agent[dict[str, Any]],
        engine: sa.Engine,
        observing: str | None = None,
        cache: sampled_model.CachedModel | None = None,
    ) -> None:
        self.engine = engine
        self.observing = observing
        self.cache = cache
        self.session: contextvars.ContextVar[Session] = contextvars.ContextVar("task8_openai_agents_attempt")
        # inspect, which reads only handles, stays as it is.
        self.agent = agent.clone(tools=[
            self.in_the_attempt(tool) if tool.name in common.TOOLS else tool for tool in agent.tools
        ])

    def in_the_attempt(self, tool: Any) -> FunctionTool:
        """
        The tool as the model knows it (its name, description and
        parameters), running task8_common's SQL in the attempt's
        transaction, on the worker's thread, where that transaction is.
        The model's arguments become the values the tool's function gets
        (function_schema: the SDK's own conversion), so both write the same.
        A tool that declares its result (@observed) is called through its
        declaration, with this SQL in place of its own function, so that
        observe, bind and the handles work as in the other methods.
        """

        declared = getattr(tool.__wrapped__, "__dory_observed__", None)
        schema = function_schema(tool.__wrapped__, strict_json_schema=bool(tool.strict_json_schema))

        async def invoke(context: Any, arguments: str) -> str:
            session = self.session.get()
            common.count_tool_attempt(tool.name)
            common.enforce_deadline(session)
            parsed = schema.params_pydantic_model(**json.loads(arguments))
            given = {name: getattr(parsed, name) for name in type(parsed).model_fields}

            def work(*_context: Any, **values: Any) -> str:
                if tool.name == "book_reservation":
                    req = context.context
                    values = {"args": values, "request_id": req["request_id"], "booking_id": req["new_booking_id"]}
                try:
                    return dump(common.TOOLS[tool.name](session, **values))
                except common.BookingRejected as e:  # raised before the booking writes anything
                    return dump({"error": str(e)})

            if declared is None:
                return work(**given)
            return str(declared.call_with(work, *([context] if declared.context else []), **given))

        return dataclasses.replace(tool, on_invoke_tool=invoke)

    def execute(self, req: dict[str, Any]) -> dict[str, Any]:
        """Attempts until one commits: each the whole run, from the first read to the reply."""

        try:
            return self.attempts(req)
        finally:
            if self.cache is not None:
                self.cache.forget(req["request_id"])

    def attempts(self, req: dict[str, Any]) -> dict[str, Any]:
        delay = RETRY_INITIAL_SECONDS
        while True:
            common.count_tool_attempt("attempt")
            try:
                with Session(self.engine) as session, session.begin():
                    common.enforce_deadline(session)
                    token = self.session.set(session)
                    try:
                        # Handles of this attempt only: a new environment for each.
                        with request_environment() as env:
                            run = Runner.run_sync(
                                self.agent, request_input(req), context=req, hooks=HOOKS, max_turns=MAX_TURNS,
                            )
                    finally:
                        self.session.reset(token)
                    reply = render(run.final_output, env.values) if self.observing else run.final_output
                items = [item.to_input_item() for item in run.new_items]
                return result_of(req, items, reply, self.observing)
            except Exception as e:
                failed = database_error(e)
                if failed is None or common.sqlstate(failed) not in common.RETRYABLE:
                    raise failed or e
            delay = backoff(delay)


# ============================================================
# dory: its events and what committed, for the records
# ============================================================

class AgentDoryEvents(DoryEvents):
    """
    DoryEvents for this host, whose model steps are named model:<model>,
    keeping per workflow the order of the events too, for the validate
    conflicts that saw no change.
    """

    PATTERNS = {
        **DoryEvents.PATTERNS,
        "reasoning_runs": r" (SPECULATE|REPAIR) execute \d+:model:\S*$",
        "reasoning_reused": r" REPAIR reuse \d+:model:\S*:",
    }

    def __init__(self) -> None:
        super().__init__()
        self.order: dict[str, list[str]] = {}

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if not message.startswith("Dory "):
            return
        workflow_id = message.split(" ", 2)[1]
        counts = self.counts.setdefault(workflow_id, Counter())
        order = self.order.setdefault(workflow_id, [])
        for name, pattern in self.patterns.items():
            if pattern.search(message):
                counts[name] += 1
                order.append(name)

    def of(self, workflow_id: str) -> dict[str, int]:
        counts = super().of(workflow_id)
        with self.lock:
            order = list(self.order.get(workflow_id, []))
        unchanged = 0
        for i, name in enumerate(order):
            if name != "conflicts":
                continue
            for later in order[i + 1:]:
                if later == "deviations":
                    break
                if later in ("conflicts", "commits", "repairs"):
                    unchanged += 1
                    break
        counts["conflicts_unchanged"] = unchanged
        return counts


def dory_statuses() -> dict[str, str]:
    """Each task 8 workflow's status, from Dory's table."""

    return workflow_statuses(common.database_url(common.TASK8_DATABASE), "task8")


def workflow_rows(statuses: dict[str, str], started: set[str], committed: set[str]) -> dict[str, Any]:
    """
    Dory's rows against the workflows whose runs returned (committed): each of
    them has one that says SUCCESS, and no other does, but for a started
    workflow whose request had timed out when it committed.
    """

    found = {wid for wid, status in statuses.items() if status == "SUCCESS"} - (started - committed)
    return {
        "expected": len(committed),
        "found": len(found),
        "missing": sorted(committed - found)[:10],
        "unexpected": sorted(found - committed)[:10],
    }


def dory_events() -> AgentDoryEvents:
    """The run's counter of Dory's DEBUG events, on the dory logger."""

    logger = logging.getLogger("dory")
    logger.setLevel(logging.DEBUG)
    for handler in list(logger.handlers):
        if isinstance(handler, DoryEvents):
            logger.removeHandler(handler)
    events = AgentDoryEvents()
    logger.addHandler(events)
    return events


# ============================================================
# A run
# ============================================================

def versions() -> dict[str, Any]:
    found = dict(common.versions())
    for package in ("openai-agents", "dory-openai-agents", "openai"):
        try:
            found[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            found[package] = None
    return found


def run(
    manifest: dict[str, Any],
    run_id: str,
    deadline: float = common.DEADLINE_SECONDS,
    variant: str = "dory",
    b_oltp: dict[str, Any] | None = None,
    observing: str | None = None,
) -> dict[str, Any]:
    """
    One run of the manifest in this process, with b_oltp beside it when
    given. variant is the method (METHODS): how the requests run.
    dory-c2a and dory-c2 call the tools
    with views (c2a) or views and handles (c2); observing (c2a or c2, from
    TASK8_OBSERVING when not given) has plain and long-ssi call them so.
    """

    if variant not in VARIANTS:
        raise ValueError(f"unknown method {variant!r}")
    method_name = METHODS[variant]
    if variant in OBSERVED:
        observing = OBSERVED[variant]
    elif method_name in ("plain", "long-ssi"):
        observing = observing or os.environ.get("TASK8_OBSERVING") or None
    else:
        observing = None
    if observing not in (None, "c2a", "c2"):
        raise ValueError(f"unknown way of observing {observing!r}: c2a or c2")
    if common.REASONING_CALLS != 4:
        raise ValueError("the three-call variant has no agent version")
    set_tracing_disabled(True)  # the SDK's traces go to OpenAI: not from a benchmark run
    common.prepare_business_database(manifest)
    url = common.database_url(common.TASK8_DATABASE)
    requests = {req["request_id"]: req for req in manifest["requests"]}
    sampler: sampled_model.Sampler | None = None
    replay: replay_model.Replay | None = None
    if SAMPLED_LATENCY is not None:
        if common.LLM.backend == "real":
            raise ValueError("TASK8_SAMPLED_LATENCY holds the fake model's calls to drawn latencies, not a real model's")
        if replay_model.is_replay(SAMPLED_LATENCY):
            replay = replay_model.load(SAMPLED_LATENCY, manifest.get("seed", 0))
        else:
            sampler = sampled_model.Sampler(sampled_model.load(SAMPLED_LATENCY), manifest.get("seed", 0))
    calibration = sampler.calibration if sampler is not None else replay.calibration if replay is not None else None
    models = Models(manifest["workers"])
    engine = sa.create_engine(url, pool_size=common.POOL_SIZE, max_overflow=0, isolation_level=ISOLATION)
    launch: dict[str, Any] = {}
    runner: DoryRunner | None = None

    def workflow_id(req: dict[str, Any]) -> str:
        return f"task8-{variant}-{run_id}-{req['request_id']}"

    try:
        model = TimedModel(models, sampler, replay)  # the agent's model, for every worker thread
        if method_name == "long-ssi":
            cache = (
                sampled_model.CachedModel(model, common._current_request.get, cache_hit) if variant in CACHED else None
            )
            method: Any = Long(build(cache or model, engine, observing=observing), engine, observing, cache)
            retry_units: str | None = "attempts"
        elif method_name == "plain":
            method = Program(build(model, with_deadline(engine), observing=observing), observing=observing)
            retry_units = "tools"
        else:
            events = dory_events()
            # plain's program, with a DoryRunner for the tools' database in
            # place of the SDK's Runner and the request's ID as the workflow's.
            runner = dory_runner(engine, deadline)
            agent = build(model, with_deadline(engine), observing=observing)
            method = Program(agent, runner, workflow_id, observing)
            limits = dataclasses.asdict(runner.dory.config)
            limits.pop("database_url", None)
            limits.pop("engine_kwargs", None)
            launch = {"dory_limits": limits}
            retry_units = None
        outcome = common.run_workers(manifest, method.execute, deadline, retry_units, b_oltp=b_oltp)
        if launch:
            outcome["launch"] = launch
        records = outcome["records"]
        if observing is not None:
            observed_bookings(engine, records)
            for record in records:
                record["observing"] = observing
        if method_name == "dory":
            # Every run of the runner is a Dory workflow, whatever its model
            # asked for. Dory makes its table at the first run, so without
            # one there is none.
            ran = {r["request_id"] for r in records}
            statuses = dory_statuses() if method.started else {}
            for record in records:
                wid = workflow_id(requests[record["request_id"]])
                record["dory"] = {**events.of(wid), "status": statuses.get(wid)}
            outcome["workflows"] = {
                # The status of the request's workflow, ERROR for one that did
                # not commit; NOT_STARTED for a request whose deadline passed
                # before its run (dory_run), None for one that was not run.
                request_id: None if request_id not in ran
                else statuses.get(workflow_id(req), "ERROR") if workflow_id(req) in method.started
                else "NOT_STARTED"
                for request_id, req in requests.items()
            }
            outcome["system_database"] = workflow_rows(statuses, method.started, {
                workflow_id(requests[r["request_id"]]) for r in records if r["outcome"] not in ("failed", "timed_out")
            })
        else:
            # No workflow records without Dory: how each request ended here.
            ended = {r["request_id"]: r["outcome"] for r in records}
            outcome["workflows"] = {
                request_id: None if ended.get(request_id) is None
                else "ERROR" if ended[request_id] in ("failed", "timed_out") else "SUCCESS"
                for request_id in requests
            }
            outcome["system_database"] = {
                "expected": len(ended), "found": len(ended), "missing": [], "unexpected": [],
            }
        for record in records:
            # All five model calls: task8_common counts its own four stages.
            made = Counter(e["stage"] for e in record["trace"] if e["kind"] == "reason")
            record["reasoning"] = {stage: made[stage] for stage in STAGES}
            record["model_usage"] = usage_of_request(record["trace"])
            if calibration is not None:
                # What the calls made would have cost the calibrated model: their classes' mean tokens.
                record["model_cost"] = sampled_model.cost(
                    {stage: n for stage, n in record["reasoning"].items() if n}, calibration
                )
            if variant in CACHED:
                hit = Counter(e["stage"] for e in record["trace"] if e["kind"] == "cache_hit")
                record["cache_hits"] = {stage: hit[stage] for stage in STAGES}
    finally:
        models.stop()
        if runner is not None:
            runner.close()  # the connections Dory kept
        engine.dispose()
    return {
        "method": variant,
        "framework": "openai-agents",
        "run_id": run_id,
        "manifest_sha256": manifest.get("sha256"),
        "reasoning_seconds": common.REASONING_SECONDS,
        "lookup_seconds": LOOKUP_SECONDS,
        **({"observing": observing} if observing else {}),
        **({"sampled": sampled_model.describe(sampler.calibration)} if sampler is not None else {}),
        **({"sampled": replay.describe()} if replay is not None else {}),
        # Only a model other than the scripted one is recorded.
        **({"llm": common.llm_record()} if common.LLM.backend != "scripted" else {}),
        "deadline_seconds": deadline,
        "server": common.server_settings(),
        "versions": versions(),
        "baseline_retry": {
            "initial_seconds": RETRY_INITIAL_SECONDS,
            "backoff": RETRY_BACKOFF,
            "max_seconds": RETRY_MAX_SECONDS,
        },
        **outcome,
    }


def exchanges_beside(argv: list[str]) -> Path | None:
    """The exchanges file beside the method's output (--out FILE): FILE's name, .model_exchanges.jsonl.gz."""

    for i, arg in enumerate(argv):
        if arg == "--out" and i + 1 < len(argv):
            out = Path(argv[i + 1])
        elif arg.startswith("--out="):
            out = Path(arg.split("=", 1)[1])
        else:
            continue
        return out.with_name(f"{out.stem}.model_exchanges.jsonl.gz")
    return None


if __name__ == "__main__":
    EXCHANGES = exchanges_beside(sys.argv[1:])
    # method_cli checks consistency by task8_common's name: on what the
    # calls read for dory-c2a and dory-c2, as before otherwise.
    common.consistency_check = consistency_check
    common.method_cli("agents", run, __doc__.splitlines()[1], variants=VARIANTS)
