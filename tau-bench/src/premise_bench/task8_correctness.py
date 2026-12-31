"""
Task8_correctness: task 8 on the OpenAI Agents SDK (task8_openai_agents),
arranged so that a method's isolation can be judged. Every task is treated as one transaction from its first read to
its booking, and two checks run on a run's records afterwards: whether
the tasks and hybrid's transactions are conflict-serializable, and whether
every booking keeps the customer's invariant. No fault is injected.

Three things differ from task 8, and nothing else:

- the budget is $400 (BUDGET): on HAT271's price ladder (157, 174, 191,
  209, 235) two fares fit up to $191 and only the customer flies from
  $209 on, so one price change can turn the right booking into another;
- the booking tool charges the fare of the moment: the payment becomes
  that fare times the passengers, whatever the agent quoted (task 8's own
  tool rejects a payment that does not add up, so a stale fare could only
  fail there, never be booked);
- hybrid's three short transactions (task8_b_oltp: seat_hold,
  price_change, ops_retime) are committed at points drawn beforehand, not
  on a clock.

A run is a fixed number of tasks (RUN_TASKS, 40) done by N threads, each
thread an agent doing its share one after another. The threads work in
rounds: a round is one task per thread, all on the round's own flight
date (forced-overlap), each on a date of its own (disjoint), or a share
of them on the round's date (overlap:<o>). One round at a time, so no
more than N tasks ever run. A round goes:

1. its opening hybrid transactions are committed (0 to OPENING_MAX; they
   set the fare and the seats the round starts from);
2. the N threads start together, each runs its task up to its first
   search and stops there;
3. once all N stand there, the N searches and the round's conflicting
   hybrid transactions (0 to CONFLICTING_MAX) are done one at a time in
   the round's drawn order; nobody goes on, and nobody books, before the
   order is done;
4. the tasks go on by themselves; the round ends when every task has
   ended (booked, rejected or timed out).

How many hybrid transactions a round has, their kinds (hybrid's mix), the
rows and the order all come from the manifest's seed, so every method
runs the same rounds. A transaction placed before a task's search leaves
that task's reads fresh (a long transaction, whose snapshot is older, is
still hit); one placed after it makes the task's search stale.

This module changes no task 8 file. install() points names at the
family's in the running process only, as task8_openai_agents_history does.
Of task8_openai_agents: HOOKS, the run's hooks (the gate: a run stops
before its first search and goes on after it, GateHooks). Of task8_common:
run_workers (the rounds), TOOLS (the search and the booking also record
which version of the HAT271 row they read and wrote, PostgreSQL's xmin,
read in the same transaction; the booking charges the fare of the moment),
business_check (the seats hybrid holds) and RECORD_SEARCH_PRICE.
task8_correctness_method installs and runs a method of task8_openai_agents;
task8_correctness_compare runs the experiment.

The checks (analyze) read only a run's output:

- conflict-serializability: a dependency graph over the tasks and the
  committed hybrid transactions. Items are the HAT271 row's seats, fare
  and estimated times; versions are the row's versions in the order the
  writes replaced one another, never the order of log times (a
  SERIALIZABLE transaction reads its snapshot). A -> B when B read what A
  wrote, when B overwrote what A read, or when B wrote an item after A.
  A cycle is a conflict cycle. Only a task's accepted execution counts:
  its committed booking and the search read in the same transaction
  (long-ssi's committed attempt, Dory's committed V), or, where every
  tool call is a transaction of its own (plain), each tool's last one;
- the invariant, for every booking: the charge is the amount the customer
  confirmed (the search's fare times the passengers), within the budget,
  and for two passengers exactly when two fares fit. A booking that
  breaks any of it is one invariant violation.

PostgreSQL only: the versions are xmin.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import random
import threading
import time
from collections import Counter, defaultdict
from typing import Any, Callable, Iterator

import sqlalchemy as sa

from premise_bench import task8_b_oltp
from premise_bench import task8_common as common
from premise_bench import task8_openai_agents as agents


BUDGET = 400
RUN_TASKS = 40  # tasks of one run, whatever the number of threads
OPENING_MAX = 4  # hybrid transactions before a round starts: 0 to this many
CONFLICTING_MAX = 3  # hybrid transactions among a round's searches: 0 to this many

# Which hybrid transactions a manifest draws: hybrid's mix, none, or only
# ops_retime (a control: nobody changes what the agents read).
HYBRID = ("mix", "none", "ops_retime")

# A hybrid transaction that meets a serialization failure is tried again.
HYBRID_RETRIES = 5

# What each write changes of the HAT271 row, as the checker's items.
ITEMS = {"seat_hold": ("seats",), "price_change": ("price",), "ops_retime": ("times",)}
TASK_READS = ("seats", "price")  # what a search and a booking read of it
TASK_WRITES = ("seats",)

# task 8's own, kept before install replaces them.
_TASK8 = {
    name: getattr(common, name)
    for name in ("run_workers", "TOOLS", "business_check", "RECORD_SEARCH_PRICE")
}


# ============================================================
# The manifest
# ============================================================

def request_text(date: str, person: dict[str, str], budget: int = BUDGET) -> str:
    """task 8's request with this budget."""

    text = common.request_text(date, person)
    phrase = f"Up to ${common.BUDGET} in total"
    if phrase not in text:
        raise RuntimeError("task 8's request no longer names its budget as expected")
    return text.replace(phrase, f"Up to ${budget} in total")


def parse_regime(regime: str) -> tuple[str, float | None]:
    """'forced-overlap', 'disjoint' or 'overlap:<o>' (the share of a round's tasks on the round's date)."""

    if regime in ("forced-overlap", "disjoint"):
        return regime, None
    kind, _, value = regime.partition(":")
    if kind == "overlap" and value and 0.0 <= float(value) <= 1.0:
        return kind, float(value)
    raise ValueError(f"regime {regime!r}: expected forced-overlap, disjoint or overlap:<o>")


def draw_hybrid(rng: random.Random, hybrid: str, requests: list[dict[str, Any]]) -> dict[str, Any]:
    """One hybrid transaction on the HAT271 row of one of the round's tasks, as task8_b_oltp draws its own."""

    if hybrid == "ops_retime":
        kind = "ops_retime"
    else:
        kinds = list(task8_b_oltp.DEFAULT_MIX)
        kind = rng.choices(kinds, weights=[task8_b_oltp.DEFAULT_MIX[k] for k in kinds])[0]
    date = rng.choice(requests)["date"]
    if kind == "seat_hold":
        params: dict[str, Any] = {"direction": "hold" if rng.random() < 0.5 else "release"}
    elif kind == "price_change":
        params = {"direction": "up" if rng.random() < 0.5 else "down"}
    else:
        params = {"delay_minutes": rng.randrange(
            0, task8_b_oltp.MAX_DELAY_MINUTES + 1, task8_b_oltp.DELAY_STEP_MINUTES
        )}
    return {"kind": kind, "date": date, "params": params}


def make_manifest(
    threads: int,
    regime: str,
    seed: int,
    hybrid: str | None = None,
    tasks: int = RUN_TASKS,
    budget: int = BUDGET,
) -> dict[str, Any]:
    """
    One run: tasks requests done by threads agents in tasks / threads
    rounds. Round k's thread w runs request fixture k * threads + w + 1;
    under forced-overlap the round's tasks book shared group k's date,
    under disjoint each its private date, under overlap:<o> a drawn share
    o of them the round's date. Each round also gets its hybrid
    transactions (hybrid: mix by default, none under disjoint) and the
    order of its searches and conflicting transactions. Every method of a
    comparison runs the same manifest.
    """

    kind, share = parse_regime(regime)
    if hybrid is None:
        hybrid = "none" if kind == "disjoint" else "mix"
    if hybrid not in HYBRID:
        raise ValueError(f"hybrid {hybrid!r}: one of {', '.join(HYBRID)}")
    if threads < 1 or tasks % threads:
        raise ValueError(f"{tasks} tasks do not divide among {threads} threads")
    rounds = tasks // threads
    if tasks > common.REQUEST_FIXTURES:
        raise ValueError(f"{tasks} tasks; the fixtures hold {common.REQUEST_FIXTURES}")
    if kind != "disjoint" and rounds > common.SHARED_GROUPS:
        raise ValueError(f"{rounds} rounds; the fixtures hold {common.SHARED_GROUPS} shared dates")

    rng = random.Random(f"task8-correctness:{regime}:{hybrid}:{threads}:{tasks}:{seed}")
    requests: list[dict[str, Any]] = []
    specs: list[dict[str, Any]] = []
    for k in range(rounds):
        if kind == "forced-overlap":
            shared = set(range(threads))
        elif kind == "disjoint":
            shared = set()
        else:
            shared = set(rng.sample(range(threads), round(share * threads)))
        in_round = []
        for w in range(threads):
            n = k * threads + w + 1
            group = k if w in shared else common.private_group(n)
            date = common.group_date(group)
            person = common.companion(n)
            in_round.append({
                **common.fixture_ids(n),
                "worker_id": w,
                "task_number": k,
                "round": k,
                "target_group": group,
                "origin": common.ORIGIN,
                "destination": common.DESTINATION,
                "date": date,
                "companion": person,
                "budget": budget,
                "request_text": request_text(date, person, budget),
            })
        requests += in_round
        opening, conflicting = [], []
        if hybrid != "none":
            opening = [draw_hybrid(rng, hybrid, in_round) for _ in range(rng.randint(0, OPENING_MAX))]
            conflicting = [draw_hybrid(rng, hybrid, in_round) for _ in range(rng.randint(0, CONFLICTING_MAX))]
        order: list[list[Any]] = [["search", r["request_id"]] for r in in_round]
        order += [["hybrid", i] for i in range(len(conflicting))]
        rng.shuffle(order)
        specs.append({"round": k, "opening": opening, "conflicting": conflicting, "order": order})

    body = {
        "policy": regime,
        "seed": seed,
        "workers": threads,
        "requests_per_worker": rounds,
        "fixture_version": common.FIXTURE_VERSION,
        "requests": requests,
        "correctness": {
            "regime": regime,
            "hybrid": hybrid,
            "tasks": tasks,
            "budget": budget,
            "rounds": specs,
        },
    }
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return {**body, "sha256": digest}


# ============================================================
# Hybrid's transactions, committed where the manifest says
# ============================================================

# The HAT271 row of a date as the calling transaction sees it: its version
# (xmin), what hybrid and the bookings change, and the transaction.
ROW = sa.text(
    "SELECT xmin::text AS version, available_economy AS seats, price_economy AS price, "
    "pg_backend_pid() AS pid, transaction_timestamp()::text AS began "
    "FROM flight_dates WHERE flight_number = :flight AND date = :date"
)

_KINDS: dict[str, Callable[..., Any]] = {
    "seat_hold": task8_b_oltp.seat_hold,
    "price_change": task8_b_oltp.price_change,
    "ops_retime": task8_b_oltp.ops_retime,
}


def row_version(session: Any, date: str) -> dict[str, Any] | None:
    row = session.execute(ROW, {"flight": common.TARGET_FLIGHT, "date": date}).mappings().first()
    return None if row is None else dict(row)


class Hybrid:
    """
    A run's hybrid transactions: task8_b_oltp's three, each committed in a
    SERIALIZABLE transaction of its own when commit() is called, with the
    row version it replaced and the one it wrote. The workload keeps the
    seats each row holds, as it does under b_oltp's runner.
    """

    def __init__(self, manifest: dict[str, Any]) -> None:
        self.workload = task8_b_oltp.Task8Workload(manifest)
        self.engine = sa.create_engine(
            common.database_url(common.TASK8_DATABASE),
            pool_size=2,
            max_overflow=0,
            isolation_level="SERIALIZABLE",
        )
        with self.engine.connect() as conn:
            self.workload.prepare(conn)
        self.events: list[dict[str, Any]] = []

    def commit(self, spec: dict[str, Any], phase: str, round_number: int, index: int) -> dict[str, Any]:
        kind, date, params = spec["kind"], spec["date"], spec["params"]
        started = time.monotonic()
        retries = 0
        while True:
            try:
                with self.engine.connect() as conn, conn.begin():
                    before = row_version(conn, date)
                    outcome = _KINDS[kind](self.workload, conn, date, params)
                    after = row_version(conn, date)
                    xid = conn.scalar(sa.text("SELECT pg_current_xact_id()::text"))
                break
            except sa.exc.DBAPIError as e:
                if common.sqlstate(e) not in common.RETRYABLE or retries >= HYBRID_RETRIES:
                    raise
                retries += 1
        if before is None or after is None:
            raise RuntimeError(f"no {common.TARGET_FLIGHT} row on {date}")
        if outcome.outcome == "committed":
            self.workload.committed(kind, date, outcome)
        wrote = after["version"] if after["version"] != before["version"] else None
        event = {
            "phase": phase,
            "round": round_number,
            "index": index,
            "kind": kind,
            "date": date,
            "params": params,
            "outcome": outcome.outcome,
            **outcome.fields,
            "replaced": before["version"],
            "wrote": wrote,
            "seats_before": before["seats"],
            "seats_after": after["seats"],
            "price_before": before["price"],
            "price_after": after["price"],
            "xid": xid,
            "retries": retries,
            "t": common._since_release(),
            "seconds": round(time.monotonic() - started, 6),
        }
        self.events.append(event)
        return event

    def rows(self) -> dict[str, dict[str, Any]]:
        return {date: self.workload.row_state(date) for date in self.workload.rows()}

    def check(self, manifest: dict[str, Any]) -> list[str]:
        """task8_b_oltp's check of the rows against what was committed."""

        return task8_b_oltp.check(common.TASK8_DATABASE, manifest, {"rows": self.rows()})

    def committed(self, xids: list[str]) -> dict[str, bool]:
        """Whether each transaction (pg_current_xact_id as text) committed."""

        found: dict[str, bool] = {}
        with self.engine.connect() as conn:
            for xid in sorted(set(xids)):
                status = conn.scalar(sa.text("SELECT pg_xact_status(CAST(:xid AS xid8))"), {"xid": xid})
                found[xid] = status == "committed"
        return found


# ============================================================
# A round's gate
# ============================================================

class RoundGate:
    """
    The order of one round: its searches and its conflicting hybrid
    transactions, one at a time. The order starts only when every task of
    the round stands before its first search (or has ended), so a hybrid
    transaction placed first still comes after every task's earlier
    steps. A task waits there for its turn, then for the whole order to
    be done before it goes on; the controller thread commits the hybrid
    transactions when their turn comes. A task that ends without having
    searched gives its turn up.
    """

    def __init__(self, spec: dict[str, Any], hybrid: Hybrid) -> None:
        self.round = spec["round"]
        self.order = spec["order"]
        self.conflicting = spec["conflicting"]
        self.hybrid = hybrid
        self.cond = threading.Condition()
        self.turn: str | None = None
        self.expected = {item[1] for item in self.order if item[0] == "search"}
        self.arrived: set[str] = set()
        self.started_at: float | None = None
        self.claimed: set[str] = set()
        self.searched: set[str] = set()
        self.done: set[str] = set()
        self.finished = False
        self.finished_at: float | None = None
        self.error: BaseException | None = None
        self.actual: list[dict[str, Any]] = []
        self.thread = threading.Thread(target=self._control, name=f"task8-round-{self.round}", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def _control(self) -> None:
        try:
            with self.cond:
                while not self.expected <= (self.arrived | self.done):
                    self.cond.wait(1.0)
                self.started_at = common._since_release()
            for item in self.order:
                if item[0] == "hybrid":
                    event = self.hybrid.commit(self.conflicting[item[1]], "conflicting", self.round, item[1])
                    self.actual.append({"item": "hybrid", "index": item[1], "t": event["t"]})
                    continue
                request_id = item[1]
                with self.cond:
                    self.turn = request_id
                    self.cond.notify_all()
                    while request_id not in self.done:
                        self.cond.wait(1.0)
                    self.turn = None
                    self.actual.append({
                        "item": "search",
                        "request_id": request_id,
                        "searched": request_id in self.searched,
                        "t": common._since_release(),
                    })
        except BaseException as e:  # the round cannot go on: let its tasks see why
            self.error = e
        finally:
            with self.cond:
                self.finished = True
                self.finished_at = common._since_release()
                self.cond.notify_all()

    def _wait(self, ready: Callable[[], bool]) -> None:
        """With the condition held: until ready(), within the calling request's deadline."""

        while not ready():
            if self.error is not None:
                break
            left = common.time_remaining()
            if left is not None and left <= 0:
                raise common.DeadlineExceeded("request deadline reached at the round's gate")
            self.cond.wait(1.0 if left is None else min(1.0, left))
        if self.error is not None:
            raise RuntimeError(f"round {self.round}'s order failed: {self.error!r}")

    def claim(self, request_id: str) -> bool:
        """True for a request's first search, once."""

        with self.cond:
            if request_id in self.claimed:
                return False
            self.claimed.add(request_id)
            return True

    def before_search(self, request_id: str) -> None:
        with self.cond:
            self.arrived.add(request_id)
            self.cond.notify_all()
            self._wait(lambda: self.turn == request_id)

    def after_search(self, request_id: str, searched: bool) -> None:
        with self.cond:
            if searched and request_id not in self.done:  # not a later search of a request that gave its turn up
                self.searched.add(request_id)
            self.done.add(request_id)
            self.cond.notify_all()

    def begins(self, request_id: str) -> None:
        """
        The request's agent starts, for the first time or again: a first
        search that had its turn and did not return (a long transaction
        aborted in it) has given the turn up.
        """

        with self.cond:
            if request_id in self.claimed and request_id not in self.done:
                self.done.add(request_id)
                self.cond.notify_all()

    def wait_finished(self) -> None:
        with self.cond:
            self._wait(lambda: self.finished)

    def ended(self, request_id: str) -> None:
        """The request is over, however it ended."""

        with self.cond:
            self.done.add(request_id)
            self.cond.notify_all()

    def report(self) -> dict[str, Any]:
        return {
            "round": self.round, "order_started": self.started_at, "finished": self.finished_at,
            "order": list(self.actual),
        }


class _Run:
    """The run in progress: its hybrid transactions and each round's gate."""

    def __init__(self, manifest: dict[str, Any], hybrid: Hybrid) -> None:
        self.specs = manifest["correctness"]["rounds"]
        self.round_of = {r["request_id"]: r["round"] for r in manifest["requests"]}
        self.hybrid = hybrid
        self.gates: dict[int, RoundGate] = {}
        self.started: dict[int, float | None] = {}
        self.error: BaseException | None = None

    def begin(self, round_number: int) -> None:
        """Before a round's tasks start: the round before is over, the opening transactions are committed."""

        try:
            previous = self.gates.get(round_number - 1)
            if previous is not None:
                self.end(previous)
            spec = self.specs[round_number]
            for i, transaction in enumerate(spec["opening"]):
                self.hybrid.commit(transaction, "opening", round_number, i)
            gate = RoundGate(spec, self.hybrid)
            self.gates[round_number] = gate
            self.started[round_number] = common._since_release()
            gate.start()
        except BaseException as e:
            self.error = e
            raise

    def end(self, gate: RoundGate) -> None:
        gate.thread.join(60)
        if gate.thread.is_alive():
            raise RuntimeError(f"round {gate.round}'s order did not end")
        if gate.error is not None:
            raise RuntimeError(f"round {gate.round}'s order failed") from gate.error

    def gate_of(self, request_id: str) -> RoundGate | None:
        return self.gates.get(self.round_of.get(request_id, -1))


_run: list[_Run | None] = [None]


# ============================================================
# The task, the tools and the harness
# ============================================================

class GateHooks(agents.Hooks):
    """
    The run's hooks with the round's gate: the request's first search
    waits for its turn in the round's order and, once made, for the order
    to be done; no booking is made before that either. Every later search
    (a long transaction's next attempt, a repair) goes straight through,
    and so do the hooks in V. They wait outside the tools, so plain and
    Dory hold no transaction open meanwhile; a long transaction is open
    anyway. A request runs alone on its thread's event loop, which the wait
    holds up. Outside a run of the family they are task 8's.
    """

    @staticmethod
    def _gate(context: Any) -> tuple[RoundGate | None, str]:
        request_id = context.context["request_id"]
        run = _run[0]
        return (None if run is None else run.gate_of(request_id)), request_id

    async def on_agent_start(self, context: Any, agent: Any) -> None:
        gate, request_id = self._gate(context)
        if gate is not None:
            gate.begins(request_id)
        await super().on_agent_start(context, agent)

    async def on_tool_start(self, context: Any, agent: Any, tool: Any) -> None:
        gate, request_id = self._gate(context)
        if gate is not None:
            if tool.name == "search_direct_flight" and gate.claim(request_id):
                gate.before_search(request_id)
            elif tool.name == "book_reservation":
                gate.wait_finished()
        await super().on_tool_start(context, agent, tool)

    async def on_tool_end(self, context: Any, agent: Any, tool: Any, result: Any) -> None:
        gate, request_id = self._gate(context)
        if gate is not None and tool.name == "search_direct_flight":
            gate.after_search(request_id, True)
            gate.wait_finished()
        await super().on_tool_end(context, agent, tool, result)


def recorded_search(
    session: Any, origin: str, destination: str, date: str, flight_number: str | None = None
) -> list[dict[str, Any]]:
    """task 8's search, and which version of the HAT271 row its transaction sees."""

    found = _TASK8["TOOLS"]["search_direct_flight"](
        session, origin=origin, destination=destination, date=date, flight_number=flight_number
    )
    row = row_version(session, date)
    if row is not None:
        common.trace(
            "cx_read", date=date, version=row["version"], seats=row["seats"], price=row["price"],
            txn=f"{row['pid']}:{row['began']}",
        )
    return found


def charge_now(args: dict[str, Any], price: int) -> dict[str, Any]:
    """The booking's arguments with the payment set to the charge at this fare (task 8 pays with one method)."""

    passengers = len(args["passengers"])
    total = price * passengers + 50 * args["nonfree_baggages"]
    if args["insurance"] == "yes":
        total += 30 * passengers
    payments = args["payment_methods"]
    if len(payments) != 1:
        return args
    return {**args, "payment_methods": [{**payments[0], "amount": total}]}


def recorded_book(session: Any, args: dict[str, Any], request_id: str, booking_id: str) -> dict[str, Any]:
    """
    The booking at the fare of the moment, and the row version it read and
    wrote: the payment is set to the fare the booking's own transaction
    sees times the passengers, then task 8's booking runs, so whatever the
    agent quoted, that is what the customer is charged. A booking ID
    already recorded for the request returns its reservation, as in task 8.
    """

    book = _TASK8["TOOLS"]["book_reservation"]
    flights = args.get("flights") or []
    date = flights[0]["date"] if len(flights) == 1 else None
    before = None if date is None else row_version(session, date)
    confirmed = sum(payment["amount"] for payment in args["payment_methods"])
    passengers = len(args["passengers"])
    facts: dict[str, Any] = {"date": date, "confirmed": confirmed, "passengers": passengers}
    if before is not None:
        facts.update(
            read=before["version"], seats=before["seats"], price=before["price"],
            txn=f"{before['pid']}:{before['began']}",
        )

    send = args
    if before is not None and before["price"] is not None:
        recorded = session.execute(
            sa.text("SELECT request_id FROM booking_audit WHERE booking_id = :booking_id"),
            {"booking_id": booking_id},
        ).scalar()
        if recorded == request_id:
            common.trace("cx_book", outcome="repeat", **facts)
            return common.get_reservation_details(session, booking_id)
        send = charge_now(args, before["price"])
    try:
        booking = book(session, args=send, request_id=request_id, booking_id=booking_id)
    except common.BookingRejected as e:
        common.trace("cx_book", outcome="rejected", detail=str(e), **facts)
        raise
    after = None if date is None else row_version(session, date)
    wrote = None
    if before is not None and after is not None and after["version"] != before["version"]:
        wrote = after["version"]
    common.trace(
        "cx_book", outcome="booked" if wrote is not None else "repeat", wrote=wrote,
        charged=sum(payment["amount"] for payment in send["payment_methods"]),
        xid=session.execute(sa.text("SELECT pg_current_xact_id()::text")).scalar(), **facts,
    )
    return booking


def business_check(
    database: str,
    manifest: dict[str, Any],
    results: list[dict[str, Any]],
    held: dict[str, int] | None = None,
) -> list[str]:
    """task 8's business check, with the seats the run's seat_hold transactions hold at its end."""

    return _TASK8["business_check"](database, manifest, results, held if held is not None else _held[0])


_held: list[dict[str, int] | None] = [None]


def consistency_check(database: str, results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    task8_openai_agents' consistency check at this family's budget: the
    bookings whose search read something else than the booking found, or
    whose reply names another charge, by the audit table and not by the
    run's records. Plain's are its stale bookings; the others have none.
    """

    saved, common.BUDGET = common.BUDGET, BUDGET
    try:
        return agents.consistency_check(database, results)
    finally:
        common.BUDGET = saved


def run_workers(
    manifest: dict[str, Any],
    execute: Callable[[dict[str, Any]], dict[str, Any]],
    deadline: float = common.DEADLINE_SECONDS,
    retry_units: str | None = None,
    b_oltp: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    task8_common.run_workers for the family: one thread per agent, and a
    barrier before every round, at which the round before is over and the
    round's opening hybrid transactions are committed; then each thread
    runs its task of the round under its own deadline. Records are task
    8's, with the round. Besides them the outcome holds the family's facts
    (correctness: each round's start, end and the order as it was done) and hybrid's (hybrid: every transaction with the row version
    it replaced and wrote, the rows' final state, task8_b_oltp's check).
    Every booking event gets committed: whether its transaction did.
    """

    from concurrent.futures import ThreadPoolExecutor

    if "correctness" not in manifest:
        raise ValueError("not a Task8_correctness manifest (task8_correctness.make_manifest)")
    if b_oltp is not None:
        raise ValueError("the family commits hybrid's transactions itself: no b_oltp spec")
    if common.MSSQL:
        raise RuntimeError("Task8_correctness reads PostgreSQL's row versions: PostgreSQL only")

    workers = manifest["workers"]
    specs = manifest["correctness"]["rounds"]
    by_round: list[dict[int, dict[str, Any]]] = [{} for _ in specs]
    for req in manifest["requests"]:
        by_round[req["round"]][req["worker_id"]] = req

    common.install_instrumentation()
    common.reset_pool_stats()
    if common.LLM.backend != "scripted":
        common.llm_client()
    hybrid = Hybrid(manifest)
    run = _Run(manifest, hybrid)
    released: list[float] = []
    current = [-1]

    def begin_round() -> None:
        if not released:
            released.append(time.monotonic())
            common._release[0] = released[0]
        run.begin(current[0] + 1)
        current[0] += 1

    barrier = threading.Barrier(workers, action=begin_round)
    records: list[dict[str, Any]] = []
    records_lock = threading.Lock()

    def worker(worker_id: int) -> None:
        for k in range(len(specs)):
            barrier.wait()
            req = by_round[k][worker_id]
            with common._executions_lock:
                common._trace.pop(req["request_id"], None)
            started = time.monotonic()
            try:
                with common.request_deadline(deadline), common.request_context(req["request_id"]):
                    try:
                        result = execute(req)
                    except Exception as e:
                        why = common.deadline_detail(e)
                        if why is not None:
                            result = common.ended(req, "timed_out", why)
                        else:
                            reason = f"{type(e).__name__}: {e}"
                            if common.sqlstate(e):
                                reason = f"{common.sqlstate(e)} {reason}"
                            result = common.ended(req, "failed", reason)
            finally:
                run.gates[k].ended(req["request_id"])
            finished = time.monotonic()
            record = {
                **result,
                "worker_id": worker_id,
                "task_number": req["task_number"],
                "round": k,
                "target_group": req["target_group"],
                "start": started - released[0],
                "end": finished - released[0],
                "latency": finished - started,
                "reasoning": common.reasoning_executions(req["request_id"]),
                "tool_attempts": common.tool_attempts(req["request_id"]),
            }
            events = common.request_trace(req["request_id"])
            record.update(common.trace_summary(events, retry_units))
            if common.LLM.backend != "scripted":
                record["model_usage"] = common.model_usage(events)
            record["trace"] = events
            with records_lock:
                records.append(record)

    _run[0] = run
    common.RECORD_SEARCH_PRICE = True
    try:
        failures: list[BaseException] = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for future in [pool.submit(worker, w) for w in range(workers)]:
                try:
                    future.result()
                except BaseException as e:  # a broken barrier in the others: keep the cause
                    failures.append(e)
        if run.error is not None:
            raise run.error
        if failures:
            raise failures[0]
        last = run.gates.get(len(specs) - 1)
        if last is not None:
            run.end(last)

        order = {req["request_id"]: i for i, req in enumerate(manifest["requests"])}
        records.sort(key=lambda r: order[r["request_id"]])
        bookings = [e for r in records for e in r["trace"] if e["kind"] == "cx_book" and e.get("xid")]
        committed = hybrid.committed([e["xid"] for e in bookings] + [e["xid"] for e in hybrid.events])
        for event in [*bookings, *hybrid.events]:
            event["committed"] = committed[event["xid"]]
        _held[0] = dict(hybrid.workload.held)
        ends: dict[int, float] = defaultdict(float)
        for record in records:
            ends[record["round"]] = max(ends[record["round"]], record["end"])
        return {
            "records": records,
            "batch_seconds": max((r["end"] for r in records), default=0.0),
            "pools": common.pool_stats(),
            "correctness": {
                "rounds": [
                    {**run.gates[k].report(), "start": run.started[k], "end": ends[k]}
                    for k in range(len(specs))
                ],
            },
            "hybrid": {"events": hybrid.events, "rows": hybrid.rows(), "check": hybrid.check(manifest)},
        }
    finally:
        common.RECORD_SEARCH_PRICE = _installed["saved"].get(
            "RECORD_SEARCH_PRICE", _TASK8["RECORD_SEARCH_PRICE"]
        )
        _run[0] = None
        hybrid.engine.dispose()


# ============================================================
# Install
# ============================================================

_installed: dict[str, Any] = {"on": False, "saved": {}}


def install() -> None:
    """Point task 8's names at the family's, in this process only; uninstall() puts task 8's back."""

    if _installed["on"]:
        raise RuntimeError("already installed")
    names: dict[str, Any] = {
        "run_workers": run_workers,
        "TOOLS": {
            **common.TOOLS,
            "search_direct_flight": recorded_search,
            "book_reservation": recorded_book,
        },
        "business_check": business_check,
    }
    _installed["saved"] = {name: getattr(common, name) for name in names}
    _installed["saved"]["RECORD_SEARCH_PRICE"] = common.RECORD_SEARCH_PRICE
    for name, value in names.items():
        setattr(common, name, value)
    _installed["hooks"], agents.HOOKS = agents.HOOKS, GateHooks()
    _installed["on"] = True


def uninstall() -> None:
    for name, value in _installed["saved"].items():
        setattr(common, name, value)
    if _installed["on"]:
        agents.HOOKS = _installed["hooks"]
    _installed["saved"] = {}
    _installed["on"] = False
    _held[0] = None


@contextlib.contextmanager
def installed() -> Iterator[None]:
    install()
    try:
        yield
    finally:
        uninstall()


# ============================================================
# The checks
# ============================================================

def accepted_execution(record: dict[str, Any]) -> dict[str, Any] | None:
    """
    The execution of a task that counts, or None for a task that did not
    end with a booking or a rejection: {"book": its booking event (the
    committed one, or the rejection; None when the agent proposed no
    booking), "read": the search's read}. The read is the one made in the
    booking's transaction when there is one (long-ssi's committed attempt,
    Dory's committed V), else the last one (plain: every tool call is a
    transaction of its own, and its last execution is the one that committed).
    """

    if record["outcome"] not in ("booked", "rejected"):
        return None
    events = record.get("trace") or []
    reads = [e for e in events if e["kind"] == "cx_read"]
    books = [e for e in events if e["kind"] == "cx_book"]
    book = None
    if record["outcome"] == "booked":
        done = [e for e in books if e["outcome"] == "booked" and e.get("committed", True)]
        if not done:
            raise ValueError(f"{record['request_id']}: booked, but no committed booking was recorded")
        book = done[-1]
    else:
        rejected = [e for e in books if e["outcome"] == "rejected"]
        book = rejected[-1] if rejected else None
    read = None
    if book is not None:
        same = [e for e in reads if e.get("txn") == book.get("txn")]
        read = same[-1] if same else None
    if read is None and reads:
        read = reads[-1]
    return {"book": book, "read": read}


def hybrid_node(event: dict[str, Any]) -> str:
    return f"hybrid:{event['round']}:{event['phase']}:{event['index']}"


def dependency_graph(
    executions: dict[str, dict[str, Any]],
    hybrid_events: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    The dependency graph of the accepted executions (by request ID) and
    the hybrid transactions that wrote: nodes, edges {(a, b): [(kind,
    item, date), ...]} with a before b, and the problems met (a version
    nobody wrote, two writes that replaced one version). Per date, the
    writes form a chain by the version each replaced; an item's writers
    are the chain's writes of that item, in the chain's order.
    """

    writes: dict[str, list[dict[str, Any]]] = defaultdict(list)
    reads: dict[str, list[dict[str, Any]]] = defaultdict(list)
    nodes: set[str] = set()
    for event in hybrid_events:
        if event.get("wrote") is None or not event.get("committed", True):
            continue
        nodes.add(hybrid_node(event))
        writes[event["date"]].append({
            "node": hybrid_node(event), "replaced": event["replaced"], "wrote": event["wrote"],
            "items": ITEMS[event["kind"]],
        })
    for request_id, execution in executions.items():
        node = f"task:{request_id}"
        nodes.add(node)
        read, book = execution["read"], execution["book"]
        if read is not None:
            reads[read["date"]].append({"node": node, "version": read["version"], "items": TASK_READS})
        if book is not None and book.get("read") is not None:
            reads[book["date"]].append({"node": node, "version": book["read"], "items": TASK_READS})
            if book.get("wrote") is not None:
                writes[book["date"]].append({
                    "node": node, "replaced": book["read"], "wrote": book["wrote"], "items": TASK_WRITES,
                })

    edges: dict[tuple[str, str], list[tuple[str, str, str]]] = defaultdict(list)
    problems: list[str] = []
    for date in sorted(set(writes) | set(reads)):
        by_replaced: dict[str, dict[str, Any]] = {}
        for write in writes[date]:
            if write["replaced"] in by_replaced:
                problems.append(f"{date}: {write['node']} and {by_replaced[write['replaced']]['node']} replaced one version")
            by_replaced[write["replaced"]] = write
        written = {write["wrote"] for write in writes[date]}
        starts = [version for version in by_replaced if version not in written]
        position: dict[str, int] = {}
        chain: list[dict[str, Any]] = []
        if writes[date]:
            if len(starts) != 1:
                problems.append(f"{date}: the writes do not form one chain ({len(starts)} first versions)")
            version = starts[0] if starts else None
            if version is not None:
                position[version] = 0
            while version in by_replaced and len(chain) <= len(writes[date]):
                write = by_replaced[version]
                chain.append(write)
                version = write["wrote"]
                position[version] = len(chain)
            if len(chain) != len(writes[date]):
                problems.append(f"{date}: {len(writes[date]) - len(chain)} writes are not on the version chain")
        else:
            seen = {read["version"] for read in reads[date]}
            if len(seen) > 1:
                problems.append(f"{date}: {len(seen)} versions read, but no write recorded")
            position = {version: 0 for version in seen}

        for item in ("seats", "price", "times"):
            writers = [(i + 1, write["node"]) for i, write in enumerate(chain) if item in write["items"]]
            for (_, a), (_, b) in zip(writers, writers[1:]):
                if a != b:
                    edges[(a, b)].append(("ww", item, date))
            for read in reads[date]:
                if item not in read["items"]:
                    continue
                at = position.get(read["version"])
                if at is None:
                    problems.append(f"{date}: {read['node']} read version {read['version']}, which no recorded write made")
                    continue
                earlier = [node for where, node in writers if where <= at]
                if earlier and earlier[-1] != read["node"]:
                    edges[(earlier[-1], read["node"])].append(("wr", item, date))
                later = next((node for where, node in writers if where > at and node != read["node"]), None)
                if later is not None:
                    edges[(read["node"], later)].append(("rw", item, date))
    return {"nodes": sorted(nodes), "edges": dict(edges), "problems": problems}


def conflict_cycles(nodes: list[str], edges: Any) -> list[list[str]]:
    """The strongly connected components of two nodes or more (Tarjan): each is a conflict cycle or several entangled."""

    after: dict[str, list[str]] = defaultdict(list)
    for a, b in edges:
        after[a].append(b)
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    found: list[list[str]] = []

    def visit(start: str) -> None:
        work = [(start, iter(sorted(after[start])))]
        index[start] = low[start] = len(index)
        stack.append(start)
        on_stack.add(start)
        while work:
            node, children = work[-1]
            for child in children:
                if child not in index:
                    index[child] = low[child] = len(index)
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(sorted(after[child]))))
                    break
                if child in on_stack:
                    low[node] = min(low[node], index[child])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    component = []
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        component.append(member)
                        if member == node:
                            break
                    if len(component) > 1:
                        found.append(sorted(component))

    for node in nodes:
        if node not in index:
            visit(node)
    return sorted(found)


def invariant_violations(book: dict[str, Any], budget: int) -> list[str]:
    """Which parts of the customer's invariant a committed booking breaks: amount, budget, passengers."""

    broken = []
    charged, passengers, price = book["charged"], book["passengers"], book["price"]
    if charged != book["confirmed"]:
        broken.append("amount")
    if charged > budget:
        broken.append("budget")
    if passengers != (2 if 2 * price <= budget else 1):
        broken.append("passengers")
    return broken


def fare_changed_after_search(
    request: dict[str, Any],
    order: list[dict[str, Any]],
    conflicting: dict[int, dict[str, Any]],
) -> bool | None:
    """
    Whether the fare on the task's date at the end of the round's order
    differs from the fare when its first search had its turn (the order
    as it was done; conflicting: the round's committed conflicting
    transactions by index). None when the task gave its turn up.
    """

    mine = next((i for i, item in enumerate(order) if item.get("request_id") == request["request_id"]), None)
    if mine is None or not order[mine].get("searched"):
        return None
    later = [
        conflicting[item["index"]] for item in order[mine + 1:]
        if item["item"] == "hybrid" and conflicting[item["index"]]["date"] == request["date"]
    ]
    return bool(later) and later[-1]["price_after"] != later[0]["price_before"]


def quantile(values: list[float], q: float) -> float | None:
    """The q-quantile by linear interpolation, None without values."""

    if not values:
        return None
    ordered = sorted(values)
    where = q * (len(ordered) - 1)
    low = int(math.floor(where))
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (where - low)


def analyze(result: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    """
    A run's verdicts: per round whether it has a conflict cycle, its tasks
    on one, its invariant violations, the tasks that completed and whether
    the round is clean (no cycle, no violation, every task completed); per
    task its part in them; and the run's totals: Inv./run, tasks on a
    conflict cycle, the rounds serializable, invariant-preserving and
    clean, completion, the tasks rejected (none is expected: the scripted
    agent proposes a booking the inventory allows), reasoning calls per
    task, the tasks' mean and P95 latency (a timed-out task counts with
    the time it took, its deadline) and the run's time.
    """

    spec = manifest["correctness"]
    budget = spec["budget"]
    requests = {r["request_id"]: r for r in manifest["requests"]}
    records = result["records"]
    hybrid_events = result["hybrid"]["events"]
    done = {entry["round"]: entry for entry in result["correctness"]["rounds"]}

    executions = {}
    for record in records:
        execution = accepted_execution(record)
        if execution is not None:
            executions[record["request_id"]] = execution
    graph = dependency_graph(executions, hybrid_events)
    cycles = conflict_cycles(graph["nodes"], graph["edges"])
    on_cycle = {node.split(":", 1)[1] for cycle in cycles for node in cycle if node.startswith("task:")}

    conflicting: dict[int, dict[int, dict[str, Any]]] = defaultdict(dict)
    for event in hybrid_events:
        if event["phase"] == "conflicting":
            conflicting[event["round"]][event["index"]] = event

    tasks = []
    for record in records:
        request = requests[record["request_id"]]
        execution = executions.get(record["request_id"])
        book = None if execution is None else execution["book"]
        broken: list[str] = []
        if record["outcome"] == "booked" and book is not None:
            broken = invariant_violations(book, budget)
        tasks.append({
            "request_id": record["request_id"],
            "round": record["round"],
            "outcome": record["outcome"],
            "completed": record["outcome"] in ("booked", "rejected"),
            "on_cycle": record["request_id"] in on_cycle,
            "violation": broken,
            "fare_changed_after_search": fare_changed_after_search(
                request, done[record["round"]]["order"], conflicting[record["round"]]
            ),
            "reasoning_calls": sum(record["reasoning"].values()),
            "latency": record["latency"],
            "passengers": None if book is None else book["passengers"],
            "confirmed": None if book is None else book["confirmed"],
            "charged": None if book is None else book.get("charged"),
        })

    rounds = []
    for round_spec in spec["rounds"]:
        k = round_spec["round"]
        mine = [t for t in tasks if t["round"] == k]
        in_cycles = [c for c in cycles if any(n.startswith(f"hybrid:{k}:") or n.split(":", 1)[1] in {t["request_id"] for t in mine} for n in c)]
        entry = {
            "round": k,
            "tasks": len(mine),
            "conflicting": len(round_spec["conflicting"]),
            "cycle": bool(in_cycles),
            "cycle_tasks": sum(1 for t in mine if t["on_cycle"]),
            "violations": sum(1 for t in mine if t["violation"]),
            "completed": sum(1 for t in mine if t["completed"]),
            "seconds": done[k]["end"] - done[k]["start"],
        }
        entry["clean"] = not entry["cycle"] and not entry["violations"] and entry["completed"] == entry["tasks"]
        rounds.append(entry)

    latencies = [t["latency"] for t in tasks]
    totals = {
        "tasks": len(tasks),
        "rounds": len(rounds),
        "inv": sum(r["violations"] for r in rounds),
        "rejected": sum(1 for t in tasks if t["outcome"] == "rejected"),
        "cycle_tasks": sum(r["cycle_tasks"] for r in rounds),
        "serializable_rounds": sum(1 for r in rounds if not r["cycle"]),
        "invariant_rounds": sum(1 for r in rounds if not r["violations"]),
        "clean_rounds": sum(1 for r in rounds if r["clean"]),
        "completed": sum(r["completed"] for r in rounds),
        "outcomes": dict(Counter(t["outcome"] for t in tasks)),
        "reasoning_calls": sum(t["reasoning_calls"] for t in tasks),
        "latency_mean": sum(latencies) / len(latencies) if latencies else None,
        "latency_p95": quantile(latencies, 0.95),
        "run_seconds": result["batch_seconds"],
    }
    return {
        "totals": totals,
        "rounds": rounds,
        "tasks": tasks,
        "cycles": cycles,
        "edges": [
            {"from": a, "to": b, "why": sorted({f"{kind} {item}" for kind, item, _ in why})}
            for (a, b), why in sorted(graph["edges"].items())
        ],
        "problems": graph["problems"] + list(result["hybrid"]["check"]),
    }


def clopper_pearson(k: int, n: int, level: float = 0.95) -> tuple[float, float]:
    """The exact (Clopper-Pearson) interval of a proportion k of n."""

    if n == 0:
        return 0.0, 1.0
    alpha = 1.0 - level

    def at_most(p: float) -> float:  # P(X <= k | p)
        return sum(math.comb(n, i) * p ** i * (1.0 - p) ** (n - i) for i in range(k + 1))

    def solve(target: Callable[[float], bool]) -> float:  # the p where target turns true, by bisection
        low, high = 0.0, 1.0
        for _ in range(60):
            mid = (low + high) / 2.0
            if target(mid):
                high = mid
            else:
                low = mid
        return (low + high) / 2.0

    lower = 0.0 if k == 0 else solve(lambda p: 1.0 - at_most(p) + math.comb(n, k) * p ** k * (1.0 - p) ** (n - k) >= alpha / 2.0)
    upper = 1.0 if k == n else solve(lambda p: at_most(p) <= alpha / 2.0)
    return lower, upper
