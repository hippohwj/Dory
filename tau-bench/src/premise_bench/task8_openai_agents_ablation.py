"""
Figure 8's ablation (E7 of the Section 7 runs) on the OpenAI Agents SDK: the
long transaction, Dory's protocol, and each of Dory's optimizations alone and
both on the ReAct agent, with the flight search moved through the task.

The task is experiment 2(c)'s family on the SDK at K = 7
(task8_openai_agents_history: 11 model calls, the profile's and N = 10),
with the search earlier: a = 2, 4, 6 or 8 model calls follow it. The agent
opens the first K + 2 - a reservations, searches, and opens the others:

    a = 2   profile, reservations 1-7, SEARCH, booking, reply
    a = 4   profile, reservations 1-5, SEARCH, reservations 6-7, booking, reply
    a = 6   profile, reservations 1-3, SEARCH, reservations 4-7, booking, reply
    a = 8   profile, reservation 1, SEARCH, reservations 2-7, booking, reply

Before every reservation is open the agent cannot know which flight it
wants, so at every a it searches the route and the date, without a flight
number, and the booking picks the flight.

The lines (LINES) are the figure's bars, in its order:

    ssi        Long-SSI: the whole task in one SERIALIZABLE transaction, tried
               again from the start until the deadline. The plain tools, those
               of base, so that the two differ in the protocol alone (the
               other figures' Long-SSI has dory-c2's tools: TASK8_OBSERVING)
    base       Dory's protocol (Section 3) with the plain tools: the model
               reads the seat counts and the fares; a change is found by V, at
               the commit
    repair     base with early validation and repair (5.2): between two model
               calls the db steps so far are checked, and repair starts at the
               first that changed
    reduction  base with observation reduction (5.1), predicate pushdown and
               variable binding: dory-c2's tools, the search returns whether
               there are seats for 2 and for 1 and whether two fares fit the
               budget; the fare is bound unread and charged by an expression
    full       both. The Dory of the other figures.

Three more run with --lines alone (OTHERS), none of them in the figure:
pushdown, predicate pushdown without variable binding (dory-c2a's tools, which
return the fare); early, pushdown with early repair; and prefix, a control:
base with repair_mode prefix, which calls the model again for everything from
the first change on. The others reuse an answer whose request is unchanged;
since every call of a ReAct agent reads the whole conversation, the two should
do the same work here. Every line of Dory skips read-only db steps in
its transactions outside V (task8_openai_agents.dory_settings).

Neither the family's files nor task 8's change. install() installs the
family with K = 7 and points names of task8_openai_agents and of
task8_common at this module's, in this process only:

- STAGES, the instructions and fake_answer follow the search's place; the
  classes of the calls keep the family's names, so the family's calibration
  gives their latencies (review_history_<i> is the call sent the i-th
  reservation, wherever the search is);
- DORY_EXTRA holds the line's repair_mode and early_validation;
- the business database's commits do not wait for the log's flush
  (task8_hybrid_ol.relax_durability, after each reset);
- with arrivals_per_min the tasks arrive one by one at that rate, whatever else
  is running (task8_hybrid_ol.open_workers), and a task's latency and deadline
  count from its arrival; without it each worker runs its tasks one after the
  other, all workers from the start;
- the workers run beside a CommitProbe: a small transaction committed every
  PROBE_INTERVAL seconds, whose times say whether the database's commits
  stalled during the run (commit_probe in the run's output);
- Dory's events are also counted by kind (EVENT_PATTERNS), and each record
  gets its exposure window (window: from the search's last run outside V to
  the commit).

consistency_check, for the method's process: what the search read must hold
for the booking that committed, seats and fare, and the reply must name the
charge.

PostgreSQL only. The configuration comes as JSON in TASK8_SDK_ABLATION:
{"position": 8, "line": "full"}, with "arrivals_per_min": 4 for tasks that
arrive at a rate. task8_openai_agents_ablation_method
installs it and runs; task8_openai_agents_ablation_compare runs the
experiment.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import os
import re
import threading
import time
from typing import Any, Callable

import sqlalchemy as sa

import dory
from premise_bench import task8_common as common
from premise_bench import task8_history as history
from premise_bench import task8_hybrid_ol as hybrid_ol
from premise_bench import task8_openai_agents as agents
from premise_bench import task8_openai_agents_history as family

HISTORY = 7  # K: the reservations a task opens
POSITIONS = (2, 4, 6, 8)  # a: the model calls after the search


@dataclasses.dataclass(frozen=True)
class Line:
    """A bar: the program's variant (its tools) and Dory's two settings, None without Dory."""

    variant: str
    early_validation: str | None
    repair_mode: str | None = "selective_reuse"  # "lineage" in the result sets up to 2026-12

    def dory_settings(self) -> dict[str, str]:
        if self.early_validation is None or self.repair_mode is None:
            return {}
        return {"repair_mode": self.repair_mode, "early_validation": self.early_validation}


LINES = {
    "ssi": Line("long-ssi", None, None),
    "base": Line("dory", "off"),
    "repair": Line("dory", "repair"),
    "reduction": Line("dory-c2", "off"),
    "full": Line("dory-c2", "repair"),
}
OTHERS = {
    "pushdown": Line("dory-c2a", "off"),
    "early": Line("dory-c2a", "repair"),
    "prefix": Line("dory", "off", "prefix"),
}
ALL_LINES = {**LINES, **OTHERS}


@dataclasses.dataclass(frozen=True)
class Configuration:
    """One line at one a; arrivals_per_min: the tasks arrive at that rate, None: 16 workers run theirs in turn."""

    position: int
    line: str
    arrivals_per_min: float | None = None

    def __post_init__(self) -> None:
        if self.position not in POSITIONS:
            raise ValueError(f"position {self.position!r}: one of {', '.join(map(str, POSITIONS))}")
        if self.line not in ALL_LINES:
            raise ValueError(f"line {self.line!r}: one of {', '.join(ALL_LINES)}")
        if self.arrivals_per_min is not None:
            hybrid_ol.check_rate(self.arrivals_per_min)

    @property
    def opened_first(self) -> int:
        """How many reservations the agent opens before it searches."""

        return opened_first(self.position)

    @property
    def settings(self) -> Line:
        return ALL_LINES[self.line]

    def to_dict(self) -> dict[str, Any]:
        """What a run records of it."""

        rate = {} if self.arrivals_per_min is None else {"arrivals_per_min": self.arrivals_per_min}
        return {"position": self.position, "line": self.line, **rate, **dataclasses.asdict(self.settings)}


def configuration_from_env(environ: Any = os.environ) -> Configuration:
    text = environ.get("TASK8_SDK_ABLATION")
    if not text:
        raise ValueError('TASK8_SDK_ABLATION is not set: a JSON object such as {"position": 8, "line": "full"}')
    given = json.loads(text)
    if not isinstance(given, dict) or set(given) - {"arrivals_per_min"} != {"position", "line"}:
        raise ValueError(f"TASK8_SDK_ABLATION {text!r}: a JSON object with position and line, and arrivals_per_min")
    return Configuration(**given)


def opened_first(position: int) -> int:
    """K + 2 - a: of the calls after the search, two are the booking's and the reply's."""

    return HISTORY + 2 - position


def stages(position: int) -> tuple[str, ...]:
    """A request's model calls, by how many tool results each is sent: the family's, the search moved."""

    names = [name for name in family.stages(HISTORY) if name != "search_params"]
    names.insert(1 + opened_first(position), "search_params")  # after the profile's result and the reservations'
    return tuple(names)


# ============================================================
# The instructions
# ============================================================

_SEARCHES = {
    # The search steps of the family's instructions, and what stands there here.
    "INSTRUCTIONS": (
        "3. Search the direct flights of that route on the date they ask for with search_direct_flight.",
        "3. Then search the direct flights of that route on the date they ask for with search_direct_flight, "
        "without a flight number.",
    ),
    "C2A_INSTRUCTIONS": (
        "3. Search the direct flights of that route on the date they ask for with search_direct_flight: ask for "
        "that flight only (flight_number), and observe only its economy fare and whether it has economy seats for "
        "2 and for 1.",
        "3. Then search the direct flights of that route on the date they ask for with search_direct_flight, "
        "without a flight number, and observe only each flight's economy fare and whether it has economy seats "
        "for 2 and for 1.",
    ),
    "C2_INSTRUCTIONS": (
        "3. Search that flight on the date they ask for with search_direct_flight: the route and date of the "
        "request and that trip's flight_number. Observe only whether it has economy seats for 2 and for 1 and "
        "whether two economy fares fit the budget",
        "3. Then search the direct flights of that route on the date they ask for with search_direct_flight: the "
        "route and date of the request, flight_number null. Observe only whether each flight has economy seats for "
        "2 and for 1 and whether two economy fares fit the budget",
    ),
}
_BOOK = "\n4. Book that same flight on that date with book_reservation"
_ALL = "open every reservation their profile lists with get_reservation_details, one a turn, in the order listed"
_HANDLE = f"fare_{HISTORY + 2}_HAT271"  # the family's: its search is tool call K + 2


def _replaced(text: str, old: str, new: str, count: int | None = 1) -> str:
    if (text.count(old) != count) if count is not None else (old not in text):
        raise RuntimeError(f"the family's instructions no longer say {old!r} as expected")
    return text.replace(old, new)


def instructions(position: int) -> dict[str, str]:
    """The family's INSTRUCTIONS, C2A_INSTRUCTIONS and C2_INSTRUCTIONS with the search after the first reservations."""

    first = opened_first(position)
    rest = HISTORY - first
    texts = {}
    for name, text in family.instructions(HISTORY).items():
        text = _replaced(text, *_SEARCHES[name])
        if name == "C2_INSTRUCTIONS":
            text = _replaced(text, _HANDLE, f"fare_{first + 2}_HAT271", None)
        if rest:
            how = ", each with observe null and bind null" if name == "C2_INSTRUCTIONS" else ""
            if first == 1:
                text = text.replace(f"{_ALL}{how}", f"{_ALL}{how.replace('each ', '')}")
            text = _replaced(text, _ALL, (
                f"open the first {first} of the reservations their profile lists with get_reservation_details, "
                "one a turn, in the order listed" if first > 1 else
                "open the first of the reservations their profile lists with get_reservation_details"
            ))
            text = _replaced(text, _BOOK, (
                f" After the search open the other {rest} reservations, one a turn, in the order listed{how}, "
                f"before you book.{_BOOK}"
            ))
        texts[name] = text
    return texts


def instructions_sha256(config: Configuration) -> str:
    """The digest of what the line's agent is told, which a run records and the runner checks."""

    name = {"long-ssi": "INSTRUCTIONS", "dory": "INSTRUCTIONS", "dory-c2a": "C2A_INSTRUCTIONS", "dory-c2": "C2_INSTRUCTIONS"}
    return hashlib.sha256(instructions(config.position)[name[config.settings.variant]].encode()).hexdigest()


# ============================================================
# The fake model
# ============================================================

def fake_answer(request: dory.ChatRequest) -> str | dory.ChatReply:
    """
    dory.FakeLLMServer's answer: after the profile the first reservations,
    in the listed order, then the search of the request's route and date,
    then the other reservations; then task 8's fake answer (the booking, the
    reply) to the conversation as task 8 has it, with the trip as its earlier
    reservation, read before the search, and the other reservations left out.
    """

    config = _installed["config"]
    results = [m for m in request.messages if m.get("role") == "tool"]
    if not results:
        return family._AGENTS["fake_answer"](request)
    first = config.opened_first
    ids = json.loads(str(results[0].get("content")))["reservations"]
    if len(ids) != HISTORY:
        raise ValueError(f"the profile lists {len(ids)} reservations, not {HISTORY}")
    text = request.last("user").removeprefix("My user ID is ").partition(". ")[2]
    if len(results) <= first:
        return _call("get_reservation_details", {"reservation_id": ids[len(results) - 1]})
    if len(results) == first + 1:
        return _call("search_direct_flight", search_arguments(agents.observing_of(request), text))
    if len(results) <= HISTORY + 1:
        return _call("get_reservation_details", {"reservation_id": ids[len(results) - 2]})
    opened = [*results[1:first + 1], *results[first + 2:HISTORY + 2]]
    read = [json.loads(str(m.get("content"))) for m in opened]
    trip = history.most_recent_on_route(read, history.requested_route(text))
    if trip is None:
        return "Sorry, I could not find your earlier trip on that route."
    kept = [results[0], opened[read.index(trip)], results[first + 1], *results[HISTORY + 2:]]
    others = [m for m in request.messages if m.get("role") != "tool"]
    return family._AGENTS["fake_answer"](dataclasses.replace(request, messages=tuple([*others, *kept])))


def _call(name: str, arguments: dict[str, Any]) -> dory.ChatReply:
    return dory.ChatReply(tool_calls=(dory.ToolCallReply(name, arguments),))


def search_arguments(observing: str | None, text: str) -> dict[str, Any]:
    """The search of the request's route and date, with the line's observe and bind and no flight number."""

    origin, destination = history.requested_route(text)
    params = {"origin": origin, "destination": destination, "date": common.requested_date(text)}
    if observing is None:
        return params
    call = agents.observed_search(observing, {"request": text, "params": {**params, "flight_number": None}})
    return {name: value for name, value in call.items() if name != "flight_number"}


# ============================================================
# The database: commits that do not wait, and how long they take
# ============================================================

PROBE_INTERVAL = 0.5  # seconds between the probe's commits
# A commit slower than this: the database stalled (a commit takes milliseconds).
STALL_SECONDS = 0.5
PROBE_KEPT = 20  # the slowest commits a run's output lists


def prepare_business_database(manifest: dict[str, Any]) -> None:
    """The family's reset, then commits that do not wait for the log's flush."""

    _installed["saved"][common]["prepare_business_database"](manifest)
    reported = hybrid_ol.relax_durability()
    if reported != "off":
        raise RuntimeError(f"synchronous_commit is {reported}, not off")


class CommitProbe:
    """
    A transaction committed every PROBE_INTERVAL seconds beside the run, on
    a connection of its own in the business database, and how long each took
    from BEGIN to COMMIT. It only writes a message to the log
    (pg_logical_emit_message), so it touches no table, waits for no row and
    is in no conflict: when it is slow, the server's commits are. Dory's
    progress rule counts it as a commit by others, so while it runs a step
    that changes by itself would be taken for contention; the controls
    without conflicts, which must have no deviation, would show one.
    """

    def __init__(self, interval: float = PROBE_INTERVAL) -> None:
        self.interval = interval
        self.commits: list[tuple[float | None, float]] = []  # (since the workers' release, seconds)
        self.error: str | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="commit-probe", daemon=True)

    def _run(self) -> None:
        engine = sa.create_engine(
            common.database_url(common.TASK8_DATABASE), pool_size=1, max_overflow=0, isolation_level="READ COMMITTED",
        )
        try:
            with engine.connect() as conn:
                while not self._stop.is_set():
                    self.commits.append(self.commit(conn))
                    self._stop.wait(self.interval)
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
        finally:
            engine.dispose()

    @staticmethod
    def commit(conn: sa.Connection) -> tuple[float | None, float]:
        started = time.monotonic()
        with conn.begin():
            conn.exec_driver_sql("SELECT pg_logical_emit_message(true, 'task8_commit_probe', '')")
        return common._since_release(started), time.monotonic() - started

    def __enter__(self) -> CommitProbe:
        self._thread.start()
        return self

    def __exit__(self, *_: Any) -> None:
        self._stop.set()
        self._thread.join(timeout=60)

    def summary(self) -> dict[str, Any]:
        return probe_summary(list(self.commits), self.interval, self.error)


def probe_summary(
    commits: list[tuple[float | None, float]], interval: float = PROBE_INTERVAL, error: str | None = None
) -> dict[str, Any]:
    """
    The probe in a run's output: how many commits since the workers were
    released (an earlier one has no time), how long they took, and the
    slowest ones with when they began.
    """

    commits = [c for c in commits if c[0] is not None]
    seconds = sorted(s for _, s in commits)
    slowest = sorted(commits, key=lambda c: c[1], reverse=True)[:PROBE_KEPT]
    return {
        "interval_seconds": interval,
        "commits": len(seconds),
        "median_seconds": round(seconds[len(seconds) // 2], 6) if seconds else None,
        "max_seconds": round(seconds[-1], 6) if seconds else None,
        "stall_seconds": STALL_SECONDS,
        "stalled_commits": sum(1 for s in seconds if s > STALL_SECONDS),
        "slowest": [{"start": round(at, 3), "seconds": round(s, 6)} for at, s in slowest],
        "error": error,
    }


def run_workers(
    manifest: dict[str, Any],
    execute: Callable[[dict[str, Any]], dict[str, Any]],
    deadline: float = common.DEADLINE_SECONDS,
    retry_units: str | None = None,
    b_oltp: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """task8_common.run_workers beside a commit probe; with arrivals_per_min task8_hybrid_ol.open_workers."""

    rate = _installed["config"].arrivals_per_min
    with CommitProbe() as probe:
        if rate is None:
            outcome = _installed["saved"][common]["run_workers"](manifest, execute, deadline, retry_units, b_oltp=b_oltp)
        else:
            outcome = hybrid_ol.open_workers(manifest, execute, rate / 60, deadline, retry_units, b_oltp=b_oltp)
    return {**outcome, "commit_probe": probe.summary()}


# ============================================================
# Checks
# ============================================================

def consistency_check(database: str, results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    task8_openai_agents.consistency_check (the seats and the fare, or the
    conditions, the search read against the booking that committed), and for
    the plain tools that the reply names the charge, as that check asks of
    the other lines.
    """

    found = agents.consistency_check(database, results)
    plain = [r for r in results if r["outcome"] == "booked" and not r.get("observing")]
    if not plain:
        return found
    engine = sa.create_engine(common.database_url(database))
    try:
        with engine.connect() as conn:
            charged = {
                request_id: charge
                for request_id, charge in conn.execute(sa.text("SELECT request_id, charge FROM booking_audit")).all()
            }
    finally:
        engine.dispose()
    return [*found, *wrong_replies(plain, charged)]


def names_charge(reply: str, charge: Any) -> bool:
    """Whether one of the dollar amounts in a reply is the charge, as a number: the plain tools' reply says $348.0."""

    return any(float(amount) == float(charge) for amount in re.findall(r"\$(\d+(?:\.\d+)?)", reply))


def wrong_replies(booked: list[dict[str, Any]], charged: dict[str, Any]) -> list[dict[str, Any]]:
    """The booked requests whose reply does not name what was charged."""

    return [
        {"request_id": r["request_id"], "wrong": ["reply"], "reply": r.get("reply"),
         "charge": None if charged.get(r["request_id"]) is None else float(charged[r["request_id"]])}
        for r in booked
        if charged.get(r["request_id"]) is None
        or not names_charge(str(r.get("reply")), charged[r["request_id"]])
    ]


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
# Install, and a run
# ============================================================

# Dory's events counted besides AgentDoryEvents' own.
EVENT_PATTERNS = {
    "reasoning_claimed": r" REPAIR claim \d+:model:\S*(:|$)",
    "early_checks": r" (SPECULATE|REPAIR) early check \d+:",
    "early_misses": r" (SPECULATE|REPAIR) early miss \d+:",
    "early_repairs": r" early repair: deviation at call \d+$",
    # The model calls split: the first run, and the repairs.
    "reasoning_first_runs": r" SPECULATE execute \d+:model:\S*$",
    "reasoning_reruns": r" REPAIR execute \d+:model:\S*$",
    "db_outside_v": r" (SPECULATE|REPAIR) run outside V \d+:",
    "retries_outside_v": r" (SPECULATE|REPAIR) \S+ outside V, wait \d+ ms \d+:",
}

_installed: dict[str, Any] = {"config": None, "saved": {}}


def install(config: Configuration | None = None, environ: Any = os.environ) -> Configuration:
    """
    The family with K = 7, then this module's names, for config
    (TASK8_SDK_ABLATION by default), in this process only; uninstall() puts
    everything back.
    """

    if _installed["config"] is not None:
        raise RuntimeError(f"already installed: {_installed['config']}")
    config = configuration_from_env(environ) if config is None else config
    if common.MSSQL:
        raise ValueError("the ablation runs on PostgreSQL: unset TASK8_DATABASE_URL")
    if common.LLM.backend == "real":
        raise ValueError("the ablation runs on the LLM replay, not on a real model")
    if os.environ.get("TASK8_OBSERVING"):
        raise ValueError("the ablation's Long-SSI has the plain tools: unset TASK8_OBSERVING")
    family.install(HISTORY, environ={})
    names: dict[Any, dict[str, Any]] = {
        agents: {
            "STAGES": stages(config.position),
            **instructions(config.position),
            "fake_answer": fake_answer,
        },
        common: {
            "DORY_EXTRA": config.settings.dory_settings(),
            "prepare_business_database": prepare_business_database,
            "run_workers": run_workers,
        },
        agents.AgentDoryEvents: {
            "PATTERNS": {**agents.AgentDoryEvents.PATTERNS, **EVENT_PATTERNS},
        },
    }
    _installed["saved"] = {
        owner: {name: getattr(owner, name) for name in given} for owner, given in names.items()
    }
    for owner, given in names.items():
        for name, value in given.items():
            setattr(owner, name, value)
    _installed["config"] = config
    return config


def uninstall() -> None:
    if _installed["config"] is None:
        return
    for owner, given in _installed["saved"].items():
        for name, value in given.items():
            setattr(owner, name, value)
    _installed["saved"] = {}
    _installed["config"] = None
    family.uninstall()


def run(
    manifest: dict[str, Any],
    run_id: str,
    deadline: float = common.DEADLINE_SECONDS,
    variant: str = "dory",
    b_oltp: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """task8_openai_agents_history.run of the line's variant, recording the configuration and each request's window."""

    config = _installed["config"]
    if config is None:
        raise RuntimeError("install() first")
    if variant != config.settings.variant:
        raise ValueError(f"{config.line} runs {config.settings.variant}, not {variant}")
    logger = logging.getLogger("dory")
    timeline = Timeline()
    logger.addHandler(timeline)
    try:
        result = family.run(manifest, run_id, deadline, variant, b_oltp)
    finally:
        logger.removeHandler(timeline)
    for record in result["records"]:
        # The workflow's ID as task8_openai_agents.run makes it.
        events = timeline.of(f"task8-{variant}-{run_id}-{record['request_id']}")
        record["window"] = window(events)
    return {**result, "ablation": {**config.to_dict(), "instructions_sha256": instructions_sha256(config)}}
