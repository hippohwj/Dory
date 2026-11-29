"""
Task 8 on the OpenAI Agents SDK: plain, long-ssi and dory of the task 8
benchmark, with each request an SDK agent whose model chooses the tools it
calls.

The data, the four database tools' SQL, the deadline, both checks and the
records are task8_common's, unchanged. What differs from the DBOS versions
(task8_isos, task8_dbos_cc, task8_dory) is the request: not the fixed body
task8_body, but an agent with three function tools, run by the SDK's run
loop. As in task8_body, code reads the customer's profile first, and the
agent is given it with the request. With the scripted model a request is
then the DBOS versions' four model calls, and three tool calls, about 4d
without conflicts:

    code                     -> get_user_details
    model (pick_history)     -> get_reservation_details
    model (search_params)    -> search_direct_flight     the hot read
    model (confirm_booking)  -> book_reservation         the hot write
    model (final_response)   -> the reply

A model that decides not to book replies in its third call. No DBOS runs
here.

Methods (--variant):

    plain       Runner.run; the profile read and each tool call are
                SERIALIZABLE transactions of their own, committed, and run
                again alone on a serialization failure.
    long-ssi    the profile read and the whole Runner.run inside one
                SERIALIZABLE transaction (Long-2PL on SQL Server), open
                through the model calls; a serialization failure rolls it
                back and all of it starts again.
    dory        plain's program as it is (the same profile read, the same
                agent, the same tools with their own transactions), run
                with dory-openai-agents' DoryRunner in place of the SDK's
                Runner. Each run is then one Dory workflow, each model call
                a compute step and each tool call a db step. The profile is
                read before the run, as plain reads it, so it is no step of
                the workflow and validate does not read it again; each
                request has a customer of its own, whose profile no other
                request changes. The model is sent what the tools returned,
                unchanged.

The program is written for the SDK (Program): no method's name is in it,
its sessions are SQLAlchemy's own, and it makes no Dory runtime. It reads
the profile, then runs the agent. The agent's tools use the database, so
they are marked @db_step, which does nothing in a run of the SDK's own
Runner. With Dory the sessions of its tools run in Dory's transaction, with
nothing changed in the program but what runs its agent.

Both baselines wait before a retry as DBOS does (RETRY_*: 1 ms, times 1.5,
up to 2 s, no jitter) and begin each tool transaction with the request's
deadline (plain on its engine, with_deadline; long-ssi with
enforce_deadline()); Dory has the request's deadline as its
deadline_seconds, and the other limits of task8_dory.

The model: TASK8_LLM real asks the model of TASK8_LLM_* ; anything else
starts dory.FakeLLMServer in this process, which answers from the
conversation alone (fake_answer: the scripted answers of task8_common, as
tool calls). A model call takes at least d (TASK8_REASONING_SECONDS),
within the request's deadline, and is counted and traced where the request
is sent, so a call Dory reuses is not counted.

A run (run()) resets the business database, runs the manifest in
task8_common.run_workers and returns what run_on_dbos returns; in place of
DBOS's workflow statuses it gives Dory's (dory_meta.workflow_status), or
for the baselines how each request ended in this process. From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core \\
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
import threading
import time
from collections import Counter
from typing import Any, Callable, TypedDict

import sqlalchemy as sa
from agents import (
    Agent,
    Model,
    OpenAIChatCompletionsModel,
    RunConfig,
    RunContextWrapper,
    RunHooks,
    Runner,
    function_tool,
    set_tracing_disabled,
)
import openai
from openai import AsyncOpenAI, DefaultAsyncHttpxClient
from sqlalchemy.orm import Session, sessionmaker

import dory
from dory._config import DoryConfig
from dory_openai_agents import DoryRunner, db_step
from premise_bench import task8_common as common
from premise_bench.task7_dory_common import DoryEvents

VARIANTS = ("plain", "long-ssi", "dory")

# A request's model calls, by how many tool results the model has been sent.
STAGES = common.STAGES

# The baselines' wait before a retry: DBOS's (dbos/_datasource.py), no jitter.
RETRY_INITIAL_SECONDS = 0.001
RETRY_BACKOFF = 1.5
RETRY_MAX_SECONDS = 2.0

# As task8_dbos_cc: memory-optimized tables take SERIALIZABLE as a table hint.
ISOLATION = "READ COMMITTED" if common.MSSQL_MEMORY else "SERIALIZABLE"

# As task8_dory: see there why SQL Server needs them.
MSSQL_OUTSIDE_V_LOCK_TIMEOUT_MS = 200
MSSQL_MEMORY_LIMIT = 1_000_000

INSTRUCTIONS = """\
You are an airline agent. The customer gives their user ID and asks for a \
booking; their profile comes with the request. Call one tool at a time.

1. When they ask for the same flight as an earlier trip, read that \
reservation with get_reservation_details.
2. Search the direct flights of that route on the date they ask for with \
search_direct_flight.
3. Book that same flight on that date with book_reservation: one-way, \
economy, the customer and the companion they name if two fares fit their \
budget, otherwise only the customer; paid with exactly one certificate that \
covers the total, charged the total; no bags and no insurance. If the flight \
is not offered or has too few seats, do not book.
4. Tell the customer what was booked, or why nothing was."""


# ============================================================
# The tools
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


def tool_functions(call: Callable[..., Any]) -> list[Callable[..., str]]:
    """
    The agent's three tools as Python functions. call(name, **arguments)
    runs the database tool of task8_common the method's way and returns
    its result.
    """

    def get_reservation_details(reservation_id: str) -> str:
        """A reservation: its flights, passengers and payment."""

        return dump(call("get_reservation_details", reservation_id=reservation_id))

    def search_direct_flight(origin: str, destination: str, date: str) -> str:
        """The direct flights from origin to destination on a date (YYYY-MM-DD), with seats and prices."""

        return dump(call("search_direct_flight", origin=origin, destination=destination, date=date))

    def book_reservation(
        wrapper: RunContextWrapper[dict[str, Any]],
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

        req = wrapper.context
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
        return dump(call(
            "book_reservation", args=args,
            request_id=req["request_id"], booking_id=req["new_booking_id"],
        ))

    return [get_reservation_details, search_direct_flight, book_reservation]


def on_this_thread(function: Callable[..., str]) -> Callable[..., Any]:
    """
    The function as an async one that runs it at once. The SDK moves a sync
    tool to another thread; the baselines' tools stay on the worker's
    thread, where its request's connection is.
    """

    @functools.wraps(function)
    async def tool(*args: Any, **kwargs: Any) -> str:
        return function(*args, **kwargs)

    return tool


class Hooks(RunHooks[Any]):
    """The run's hooks: task8_common's test seam after the search, where task8_body has it. Workflow code."""

    async def on_tool_end(self, context: Any, agent: Any, tool: Any, result: Any) -> None:
        if tool.name == "search_direct_flight":
            common.inject("after_search")


HOOKS = Hooks()


# ============================================================
# The model
# ============================================================

# Before the profile, in what the agent is given.
PROFILE = "\n\nCustomer profile: "


def request_input(req: dict[str, Any], profile: dict[str, Any]) -> str:
    """
    What the agent is given: what the customer says (who they are, then
    task 8's request), and their profile, which the program has read
    (get_user_details: name, date of birth, payment methods, reservation IDs).
    """

    return f"My user ID is {req['customer_id']}. {req['request_text']}{PROFILE}{dump(profile)}"


def tool_results(items: list[Any]) -> int:
    """How many tool results a model input holds."""

    return sum(1 for item in items if isinstance(item, dict) and item.get("type") == "function_call_output")


def fake_answer(request: dory.ChatRequest) -> str | dory.ChatReply:
    """
    dory.FakeLLMServer's answer: it reads the conversation, as a model
    would, and answers what task8_common's scripted answers say, as the
    next tool call or as the reply.
    """

    said, _, profile = request.last("user").partition(PROFILE)
    text = said.removeprefix("My user ID is ").partition(". ")[2]
    results = [str(m.get("content")) for m in request.messages if m.get("role") == "tool"]

    def call(name: str, arguments: dict[str, Any]) -> dory.ChatReply:
        return dory.ChatReply(tool_calls=(dory.ToolCallReply(name, arguments),))

    history: list[list[Any]] = [["request", text], ["user", json.loads(profile)]]
    pick = common.scripted_answer("pick_history", history)
    history.append(["pick", pick])
    if not results:
        return call("get_reservation_details", {"reservation_id": pick["reservation_id"]})
    history.append(["past", json.loads(results[0])])
    params = common.scripted_answer("search_params", history)
    history.append(["params", params])
    if len(results) == 1:
        return call("search_direct_flight", {k: params[k] for k in ("origin", "destination", "date")})
    history.append(["search", json.loads(results[1])])
    proposal = common.scripted_answer("confirm_booking", history)
    history.append(["proposal", proposal])
    if len(results) == 2:
        if proposal["action"] == "book":
            return call("book_reservation", proposal["args"])
        return str(common.scripted_answer("final_response", history)["text"])
    booked = json.loads(results[2])
    if isinstance(booked, dict) and "error" in booked:
        history.append(["booking_error", booked["error"]])
    else:
        history.append(["booking", booked])
    return str(common.scripted_answer("final_response", history)["text"])


class TimedModel(Model):
    """
    The model as a request calls it: counted and traced per call (the
    stage by the tool results it is sent), at least d long, and never past
    the request's deadline. A connection error, 429 or 5xx is tried again
    as task8_common's model_completion does: up to LLM.max_retries times,
    1, 2, 4 ... s apart (at most 30), within the deadline. Inside Dory's
    model step, so a call Dory reuses does not come here.
    """

    def __init__(self, inner: Model) -> None:
        self.inner = inner
        self.model = getattr(inner, "model", None)

    async def get_response(self, system_instructions: Any, input: Any, *args: Any, **kwargs: Any) -> Any:
        count = tool_results(input) if isinstance(input, list) else 0
        stage = STAGES[min(count, len(STAGES) - 1)]
        common.count_execution(stage)
        started = time.monotonic()
        usage: dict[str, Any] = {"retries": 0, "model_seconds": 0.0}
        try:
            while True:
                left = common.time_remaining()
                if left is not None and left <= 0:
                    raise common.DeadlineExceeded(f"request deadline passed {-left:.3f} s ago")
                sent = time.monotonic()
                try:
                    response = await asyncio.wait_for(
                        self.inner.get_response(system_instructions, input, *args, **kwargs), left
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
            usage.pop("error", None)
            usage.update(
                model_seconds=round(usage["model_seconds"] + time.monotonic() - sent, 6),
                prompt_tokens=response.usage.input_tokens,
                completion_tokens=response.usage.output_tokens,
            )
            rest = common.REASONING_SECONDS - (time.monotonic() - started)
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
            common.trace(
                "reason", stage=stage, start=common._since_release(started),
                seconds=round(time.monotonic() - started, 6), **usage,
            )

    def stream_response(self, *args: Any, **kwargs: Any) -> Any:
        return self.inner.stream_response(*args, **kwargs)


class Models:
    """
    The run's model: one client per worker thread, since a client lives on
    one event loop. The clients of `workers` threads are made here, before
    the workers are released, as task8_common makes its one client; a
    thread takes one at its first call. The client itself never retries:
    TimedModel does, within the request's deadline.
    """

    def __init__(self, workers: int = 0) -> None:
        self.server: dory.FakeLLMServer | None = None
        self.real = common.LLM.backend == "real"
        if not self.real:
            self.server = dory.FakeLLMServer(fake_answer, latency_seconds=(0.0, 0.0)).start()
        self.name = common.LLM.model or common.FAKE_MODEL
        self._local = threading.local()
        self._lock = threading.Lock()
        self._made = [self._make() for _ in range(workers)]

    def _make(self) -> Model:
        if self.server is not None:
            # Reached directly, whatever proxy the environment names.
            client = AsyncOpenAI(
                base_url=self.server.base_url, api_key="fake", timeout=common.LLM.timeout,
                max_retries=0, http_client=DefaultAsyncHttpxClient(trust_env=False),
            )
        else:
            client = AsyncOpenAI(
                base_url=common.LLM.base_url, api_key=common.LLM.api_key or "unused",
                timeout=common.LLM.timeout, max_retries=0,
            )
        return TimedModel(OpenAIChatCompletionsModel(model=self.name, openai_client=client))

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


# ============================================================
# A request's result, from the items of its run
# ============================================================

def result_of(req: dict[str, Any], items: list[Any], reply: Any) -> dict[str, Any]:
    """
    task8_body's result from an agent run's items (the tool calls and
    their results, as input items) and its final output: the outcome, the
    booking, the reply and search_seats, the target's economy seats the
    search returned (with b_oltp also search_price).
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


# ============================================================
# The program: each tool call a transaction of its own
# ============================================================

class Program:
    """
    The application, written for the SDK: it reads the customer's
    profile, then runs the agent with it. The profile read and the agent's
    three tools are each a SERIALIZABLE transaction of its own that it runs
    again on a serialization failure. The tools use the database, so they
    are marked @db_step, which does nothing by itself. plain runs the agent
    with the SDK's Runner. dory runs it with a DoryRunner in its place
    (run), and nothing else changes: the profile is read before the run,
    outside the workflow.
    """

    def __init__(self, engine: sa.Engine, models: Models) -> None:
        self.models = models
        self.sessions = sessionmaker(engine)
        # What runs the agent for a request: the SDK's Runner.run_sync.
        self.runner: Callable[..., Any] = lambda req, *args, **kwargs: Runner.run_sync(*args, **kwargs)
        tools = [
            function_tool(db_step(on_this_thread(f)), failure_error_function=None)
            for f in tool_functions(self.call)
        ]
        self.agent = Agent(name="task8", instructions=INSTRUCTIONS, tools=tools)

    def call(self, name: str, **arguments: Any) -> Any:
        """One database tool: a transaction, run again alone on a serialization failure."""

        delay = RETRY_INITIAL_SECONDS
        while True:
            common.count_tool_attempt(name)
            try:
                with self.sessions.begin() as session:
                    return common.TOOLS[name](session, **arguments)
            except common.BookingRejected as e:  # raised before the booking writes anything
                return {"error": str(e)}
            except Exception as e:
                if common.sqlstate(e) not in common.RETRYABLE:
                    raise
            delay = backoff(delay)

    def execute(self, req: dict[str, Any]) -> dict[str, Any]:
        try:
            profile = self.call("get_user_details", user_id=req["customer_id"])
            run = self.runner(
                req, self.agent, request_input(req, profile), context=req, hooks=HOOKS,
                run_config=RunConfig(model=self.models.model()),
            )
        except Exception as e:
            raise database_error(e) or e
        return result_of(req, [item.to_input_item() for item in run.new_items], run.final_output)


def with_deadline(engine: sa.Engine) -> sa.Engine:
    """
    The program's engine for plain: every transaction on it begins as
    task8_common.enforce_deadline begins a tool transaction of the DBOS
    versions (DeadlineExceeded when no time is left; else its statements
    are cancelled, 57014, at the request's deadline). The deadline is the
    benchmark's, not the program's, so it is set here and not in the tools.
    With Dory the tools' SQL runs on Dory's connections, not on this engine,
    and Dory holds the deadline itself (deadline_seconds); the profile read,
    before the run, is on this engine there too.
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
    def __init__(self, engine: sa.Engine, models: Models) -> None:
        self.engine, self.models = engine, models
        self.session: contextvars.ContextVar[Session] = contextvars.ContextVar("task8_openai_agents_attempt")
        tools = [function_tool(on_this_thread(f), failure_error_function=None) for f in tool_functions(self.call)]
        self.agent = Agent(name="task8", instructions=INSTRUCTIONS, tools=tools)

    def call(self, name: str, **arguments: Any) -> Any:
        """One database tool, in the attempt's transaction."""

        session = self.session.get()
        common.count_tool_attempt(name)
        common.enforce_deadline(session)
        try:
            return common.TOOLS[name](session, **arguments)
        except common.BookingRejected as e:  # raised before the booking writes anything
            return {"error": str(e)}

    def execute(self, req: dict[str, Any]) -> dict[str, Any]:
        """Attempts until one commits: each the whole run, from the first read to the reply."""

        delay = RETRY_INITIAL_SECONDS
        while True:
            common.count_tool_attempt("attempt")
            try:
                with Session(self.engine) as session, session.begin():
                    common.enforce_deadline(session)
                    token = self.session.set(session)
                    try:
                        profile = self.call("get_user_details", user_id=req["customer_id"])
                        run = Runner.run_sync(
                            self.agent, request_input(req, profile), context=req, hooks=HOOKS,
                            run_config=RunConfig(model=self.models.model()),
                        )
                    finally:
                        self.session.reset(token)
                return result_of(req, [item.to_input_item() for item in run.new_items], run.final_output)
            except Exception as e:
                failed = database_error(e)
                if failed is None or common.sqlstate(failed) not in common.RETRYABLE:
                    raise failed or e
            delay = backoff(delay)


# ============================================================
# dory
# ============================================================

def dory_settings(deadline: float) -> dict[str, Any]:
    """Dory's settings for a run, as task8_dory's: limits that never end a request before its deadline."""

    return {
        "tenant_id": "task8",
        "engine_kwargs": {"pool_size": common.POOL_SIZE, "max_overflow": 0},
        "deadline_seconds": deadline,
        "max_attempts": 1000,
        "max_step_executions": 100_000,
        "progress_stall_seconds": deadline,
        **({"outside_v_lock_timeout_ms": MSSQL_OUTSIDE_V_LOCK_TIMEOUT_MS} if common.MSSQL else {}),
        **(
            {"max_validations": MSSQL_MEMORY_LIMIT, "max_step_deviations": MSSQL_MEMORY_LIMIT}
            if common.MSSQL_MEMORY else {}
        ),
    }


class AgentDoryEvents(DoryEvents):
    """
    DoryEvents for this host, whose model steps are named model:<model>,
    keeping per workflow the order of the events too (as task8_dory's
    OrderedDoryEvents), for the validate conflicts that saw no change.
    """

    PATTERNS = {
        **DoryEvents.PATTERNS,
        "reasoning_runs": r" (PREPARE|REPAIR) execute \d+:model:\S*$",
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


def workflow_budgets() -> dict[str, dict[str, Any]]:
    """Each task 8 workflow's status, attempts and step executions, from Dory's status table."""

    engine = sa.create_engine(common.database_url(common.TASK8_DATABASE))
    try:
        with engine.connect() as conn:
            rows = conn.execute(sa.text(
                "SELECT workflow_id, status, error_reason, attempts_used, "
                "step_executions_used, max_step_executions "
                "FROM dory_meta.workflow_status WHERE tenant_id = 'task8'"
            )).mappings().all()
    finally:
        engine.dispose()
    return {row["workflow_id"]: dict(row) for row in rows}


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
) -> dict[str, Any]:
    """One run of the manifest in this process, with b_oltp beside it when given."""

    if variant not in VARIANTS:
        raise ValueError(f"unknown method {variant!r}")
    if common.REASONING_CALLS != 4:
        raise ValueError("the three-call variant has no agent version")
    set_tracing_disabled(True)  # the SDK's traces go to OpenAI: not from a benchmark run
    common.prepare_business_database(manifest)
    url = common.database_url(common.TASK8_DATABASE)
    requests = {req["request_id"]: req for req in manifest["requests"]}
    models = Models(manifest["workers"])
    engine = sa.create_engine(url, pool_size=common.POOL_SIZE, max_overflow=0, isolation_level=ISOLATION)
    launch: dict[str, Any] = {}
    runner: DoryRunner | None = None

    def workflow_id(req: dict[str, Any]) -> str:
        return f"task8-{variant}-{run_id}-{req['request_id']}"

    try:
        if variant == "long-ssi":
            method: Any = Long(engine, models)
            retry_units: str | None = "attempts"
        else:
            method = Program(with_deadline(engine), models)  # plain and dory: the same program
            retry_units = "tools"
        if variant == "dory":
            if common.MSSQL:
                from premise_bench import task8_mssql

                # Dory's progress rule reads Change Tracking on SQL Server.
                task8_mssql.enable_change_tracking(common.TASK8_DATABASE)
            settings = dory_settings(deadline)
            events = dory_events()

            # What makes a run of the program a Dory workflow: a DoryRunner
            # for the tools' database runs the agent, in place of the SDK's
            # Runner, with the request's ID as the workflow's. (The program
            # marks its three tools @db_step: all act only in the database.)
            runner = dory_runner = DoryRunner(engine, **settings)

            def dory_run(req: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
                config = dataclasses.replace(kwargs.pop("run_config"), workflow_name=f"task8-{variant}")
                return dory_runner.run_sync(*args, workflow_id=workflow_id(req), run_config=config, **kwargs)

            method.runner = dory_run
            resolved = DoryConfig.from_settings({**settings, "database_url": url})  # type: ignore[typeddict-item]
            limits = dataclasses.asdict(resolved)
            limits.pop("database_url", None)
            limits.pop("engine_kwargs", None)
            launch = {"dory_limits": limits}
            retry_units = None
        outcome = common.run_workers(manifest, method.execute, deadline, retry_units, b_oltp=b_oltp)
        if launch:
            outcome["launch"] = launch
        records = outcome["records"]
        if variant == "dory":
            # Every run of the runner is a Dory workflow, whatever its model
            # asked for: one is expected of each request that was run. Dory
            # makes its tables at the first run, so without one there are none.
            ran = {r["request_id"] for r in records}
            expected = {workflow_id(req) for request_id, req in requests.items() if request_id in ran}
            budgets = workflow_budgets() if ran else {}
            for record in records:
                wid = workflow_id(requests[record["request_id"]])
                budget = budgets.get(wid, {})
                record["dory"] = {
                    **events.of(wid),
                    "status": budget.get("status"),
                    "error_reason": budget.get("error_reason"),
                    "attempts_used": budget.get("attempts_used"),
                    "step_executions": budget.get("step_executions_used"),
                    "max_step_executions": budget.get("max_step_executions"),
                }
            outcome["workflows"] = {
                # Dory's status of the request's workflow.
                request_id: budgets.get(workflow_id(req), {}).get("status")
                for request_id, req in requests.items()
            }
            found = set(budgets)
        else:
            # No workflow records without Dory: how each request ended here.
            ended = {r["request_id"]: r["outcome"] for r in records}
            outcome["workflows"] = {
                request_id: None if ended.get(request_id) is None
                else "ERROR" if ended[request_id] in ("failed", "timed_out") else "SUCCESS"
                for request_id in requests
            }
            expected = found = set(ended)
        outcome["system_database"] = {
            "expected": len(expected),
            "found": len(found),
            "missing": sorted(expected - found)[:10],
            "unexpected": sorted(found - expected)[:10],
        }
        for record in records:
            record["model_usage"] = common.model_usage(record["trace"])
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
        # As run_on_dbos: only a model other than the scripted one is recorded.
        **({"llm": common.llm_record()} if common.LLM.backend != "scripted" else {}),
        "deadline_seconds": deadline,
        "server": common.server_settings(),
        "versions": versions(),
        "dbos_retry": {
            "initial_seconds": RETRY_INITIAL_SECONDS,
            "backoff": RETRY_BACKOFF,
            "max_seconds": RETRY_MAX_SECONDS,
        },
        **outcome,
    }


if __name__ == "__main__":
    common.method_cli("agents", run, __doc__.splitlines()[1], variants=VARIANTS)
