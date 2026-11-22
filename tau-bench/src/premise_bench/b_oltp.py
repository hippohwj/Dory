"""
b_oltp: short OLTP transactions running beside an agent benchmark, on the
same database, closed loop like TPC-C's terminals.

This module is the framework and knows no business table. A workload (for
task 8, task8_b_oltp.Task8Workload) supplies the transaction kinds, draws a
transaction's row and parameters, and runs it on a connection; the
framework runs it:

- threads: Spec.threads threads, each with a connection of its own, made
  before the run starts (Runner.prepare) and released together
  (Runner.start, the benchmark's start barrier).
- Closed loop: a thread waits a think time (exponential, mean
  Spec.think), runs one transaction, and waits again. It starts with a
  think time, so the threads do not all begin at the barrier's release.
- Mix: before each transaction the thread draws its kind by Spec.mix's
  weights; any thread may run any kind.
- Determinism: each thread draws its kinds, rows, parameters, steps and
  think times from five random sequences of its own, seeded by the seed,
  the thread number and the sequence's name, so with the same seed thread
  i's k-th transaction is drawn the same in every run; only its start
  time differs. A sequence added later (step was) changes none of the
  others' draws.
- One transaction per row at a time: a lock per row in this process, so
  two b_oltp transactions never conflict with each other in the database.
- Retries: 40001 or 40P01 is retried MAX_RETRIES times, the backoff
  starting at BACKOFF_SECONDS and doubling; still failing, or failing with
  another database error, the transaction is recorded as failed. A
  database whose driver does not give these codes has the runner told how
  to read an error's (Runner's code_of).
- Stop (Runner.stop): a transaction already running completes; a thread
  thinking or waiting for its row starts nothing more.
- Records: one event per transaction (Runner.events), a line every
  REPORT_SECONDS on stdout while it runs, and Runner.summary(): counts by
  kind and outcome, throughput, latency and lock waits, and per row the
  committed writes and their rate.

A transaction runs on its thread's connection in the isolation level of
its engine (task 8: SERIALIZABLE). The workload's execute() returns an
Outcome: committed (it changed the row) or skipped (it found nothing to
do, e.g. no seats to hold), with the fields its event records and an
effect that Workload.committed() applies to the workload's own state
after the commit (never after a rollback).
"""

from __future__ import annotations

import dataclasses
import random
import threading
import time
from collections import Counter
from typing import Any, Callable, Hashable, Protocol

import sqlalchemy as sa


RETRYABLE = ("40001", "40P01")
MAX_RETRIES = 3
BACKOFF_SECONDS = 0.05
REPORT_SECONDS = 5.0

STREAMS = ("kind", "row", "params", "think", "step")


# ============================================================
# Configuration
# ============================================================

@dataclasses.dataclass(frozen=True)
class Spec:
    """threads (0: no b_oltp), think (mean think time, s) and mix (kind -> weight, 100 in all)."""

    threads: int
    think: float
    mix: dict[str, int]

    @classmethod
    def from_dict(cls, data: dict[str, Any], kinds: tuple[str, ...]) -> Spec:
        """A spec checked against the workload's kinds; ValueError names what is wrong."""

        unknown = set(data) - {"threads", "think", "mix"}
        if unknown:
            raise ValueError(f"unknown b_oltp settings: {sorted(unknown)}")
        threads = data.get("threads", 0)
        if not isinstance(threads, int) or isinstance(threads, bool) or threads < 0:
            raise ValueError(f"threads {threads!r}: a whole number, 0 or more")
        think = data.get("think")
        if threads and (not isinstance(think, (int, float)) or isinstance(think, bool) or think <= 0):
            raise ValueError(f"think {think!r}: a positive number of seconds, needed when threads > 0")
        mix = dict(data.get("mix") or {})
        wrong = set(mix) - set(kinds)
        if wrong:
            raise ValueError(f"mix names unknown kinds {sorted(wrong)}; the kinds are {list(kinds)}")
        for kind, weight in mix.items():
            if not isinstance(weight, int) or isinstance(weight, bool) or weight < 0:
                raise ValueError(f"mix {kind}: {weight!r}, a whole number, 0 or more")
        if threads and sum(mix.values()) != 100:
            raise ValueError(f"mix {mix}: the weights add up to {sum(mix.values())}, not 100")
        return cls(threads=threads, think=float(think) if think is not None else 0.0,
                   mix={kind: mix.get(kind, 0) for kind in kinds})

    def to_dict(self) -> dict[str, Any]:
        return {"threads": self.threads, "think": self.think, "mix": dict(self.mix)}


# ============================================================
# The workload's side
# ============================================================

@dataclasses.dataclass
class Outcome:
    """What a transaction did: committed or skipped, its event's fields, and the effect to apply after commit."""

    outcome: str
    fields: dict[str, Any] = dataclasses.field(default_factory=dict)
    effect: Any = None


class Workload(Protocol):
    kinds: tuple[str, ...]

    def rows(self) -> list[Hashable]:
        """Every row a transaction may run on (the summary reports each); events record the row as it is, so a JSON value."""

    def draw(
        self, kind: str, row_rng: random.Random, params_rng: random.Random, step_rng: random.Random
    ) -> tuple[Hashable, dict[str, Any], dict[str, Any]]:
        """A transaction of this kind: its row, the fields its event records, its parameters
        (step_rng: a sequence of its own for a size that only some settings draw)."""

    def execute(self, conn: sa.Connection, kind: str, row: Hashable, params: dict[str, Any]) -> Outcome:
        """Run it on conn, inside a transaction the framework begins and commits."""

    def committed(self, kind: str, row: Hashable, outcome: Outcome) -> None:
        """Apply a committed transaction's effect to the workload's own state."""

    def row_state(self, row: Hashable) -> dict[str, Any]:
        """The workload's state of a row, for the summary."""


# ============================================================
# Transactions
# ============================================================

def sqlstate(error: BaseException) -> str | None:
    original = getattr(error, "orig", None)
    return getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)


def transaction(
    conn: sa.Connection,
    work: Callable[[sa.Connection], Outcome],
    retries: int = MAX_RETRIES,
    backoff: float = BACKOFF_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    code_of: Callable[[BaseException], str | None] = sqlstate,
) -> tuple[Outcome | None, int, list[str | None]]:
    """
    work(conn) in a transaction, retried after 40001 or 40P01 at most
    retries times. Returns its outcome (None: it failed), the retries made
    and the SQLSTATE of each error met (code_of reads it from the error).
    """

    codes: list[str | None] = []
    made = 0
    while True:
        try:
            with conn.begin():
                outcome = work(conn)
            return outcome, made, codes
        except sa.exc.DBAPIError as e:
            if conn.in_transaction():
                conn.rollback()
            code = code_of(e)
            codes.append(code)
            if code in RETRYABLE and made < retries:
                made += 1
                sleep(backoff)
                backoff *= 2
                continue
            return None, made, codes


def quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = q * (len(ordered) - 1)
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def _ms(seconds: float | None) -> float | None:
    return None if seconds is None else round(seconds * 1000, 3)


# ============================================================
# The runner
# ============================================================

class Runner:
    """The threads of one run: prepare(), start() at the barrier, stop() when the benchmark ends, summary()."""

    def __init__(
        self,
        spec: Spec,
        workload: Workload,
        engine: sa.Engine,
        seed: int,
        report: Callable[[str], None] | None = print,
        report_seconds: float = REPORT_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        code_of: Callable[[BaseException], str | None] = sqlstate,
    ) -> None:
        self.spec = spec
        self.workload = workload
        self.engine = engine
        self.seed = seed
        self.events: list[dict[str, Any]] = []
        self._report = report
        self._report_seconds = report_seconds
        self._clock = clock
        self._code_of = code_of
        self._weights = [spec.mix.get(kind, 0) for kind in workload.kinds]
        self._locks: dict[Hashable, threading.Lock] = {row: threading.Lock() for row in workload.rows()}
        self._lock = threading.Lock()  # events, counters, errors
        self._go = threading.Event()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._connections: list[sa.Connection] = []
        self._errors: list[str] = []
        self._waiting = 0  # threads waiting for a row
        self._running = 0  # threads in a transaction
        self._reporter: threading.Thread | None = None
        self.started_at: float | None = None
        self.stopped_at: float | None = None

    # The run

    def prepare(self) -> None:
        """Connect every thread and start it, waiting for start()."""

        for number in range(self.spec.threads):
            self._connections.append(self.engine.connect())
        for number in range(self.spec.threads):
            thread = threading.Thread(target=self._thread, args=(number,), name=f"b_oltp-{number}", daemon=True)
            self._threads.append(thread)
            thread.start()

    def start(self, at: float | None = None) -> None:
        """Release the threads; at is the run's start on the clock (the barrier's release)."""

        self.started_at = self._clock() if at is None else at
        self._go.set()
        if self._report is not None and self.spec.threads:
            self._reporter = threading.Thread(target=self._reporting, name="b_oltp-report", daemon=True)
            self._reporter.start()

    def stop(self) -> None:
        """No new transaction starts; wait for the running ones. Raises if a thread died of an error."""

        self._stop.set()
        self._go.set()  # a run that never started
        for thread in self._threads:
            thread.join()
        if self._reporter is not None:
            self._reporter.join()
        if self.stopped_at is None:
            self.stopped_at = self._clock()
        for conn in self._connections:
            conn.close()
        self._connections.clear()
        if self._errors:
            raise RuntimeError(f"b_oltp: {len(self._errors)} thread(s) failed: {self._errors[0]}")

    def _since(self, moment: float) -> float:
        return moment - (self.started_at or 0.0)

    def _thread(self, number: int) -> None:
        rng = {name: random.Random(f"b_oltp:{self.seed}:{number}:{name}") for name in STREAMS}
        conn = self._connections[number]
        kinds = self.workload.kinds
        self._go.wait()
        sequence = 0
        try:
            while not self._stop.is_set():
                if self._stop.wait(rng["think"].expovariate(1.0 / self.spec.think)):
                    break
                kind = rng["kind"].choices(kinds, weights=self._weights)[0]
                row, fields, params = self.workload.draw(kind, rng["row"], rng["params"], rng["step"])
                asked = self._clock()
                with self._lock:
                    self._waiting += 1
                lock = self._locks[row]
                lock.acquire()
                try:
                    with self._lock:
                        self._waiting -= 1
                    if self._stop.is_set():
                        break
                    with self._lock:
                        self._running += 1
                    began = self._clock()
                    outcome, retries, codes = transaction(
                        conn, lambda c: self.workload.execute(c, kind, row, params), code_of=self._code_of
                    )
                    if outcome is not None and outcome.outcome == "committed":
                        self.workload.committed(kind, row, outcome)
                    ended = self._clock()
                finally:
                    lock.release()
                with self._lock:
                    self._running -= 1
                    self.events.append({
                        "thread": number,
                        "sequence": sequence,
                        "kind": kind,
                        "row": row,
                        **fields,
                        "start": round(self._since(asked), 6),
                        "end": round(self._since(ended), 6),
                        "lock_wait": round(began - asked, 6),
                        "outcome": "failed" if outcome is None else outcome.outcome,
                        "retries": retries,
                        "sqlstate": codes[-1] if codes else None,
                        **({"sqlstates": codes} if len(codes) > 1 else {}),
                        "params": params,
                        **({} if outcome is None else outcome.fields),
                    })
                sequence += 1
        except Exception as e:  # a bug, not a database error: the run fails at stop()
            with self._lock:
                self._errors.append(f"thread {number}: {type(e).__name__}: {e}")

    def _reporting(self) -> None:
        last = 0
        while not self._stop.wait(self._report_seconds):
            with self._lock:
                window = self.events[last:]
                last = len(self.events)
                waiting, running = self._waiting, self._running
            now = self._since(self._clock())
            counts = Counter(e["kind"] for e in window)
            tpm = ", ".join(
                f"{kind} {counts[kind] * 60 / self._report_seconds:.0f}" for kind in self.workload.kinds
            )
            p90 = quantile([e["end"] - e["start"] for e in window], 0.9)
            self._report(
                f"b_oltp {now:.0f} s: tpm {tpm}; p90 {_ms(p90) or 0:.1f} ms; "
                f"waiting for a row {waiting}, in a transaction {running}"
            )

    # The summary

    def summary(self) -> dict[str, Any]:
        """Counts, throughput, latency, lock waits and per-row writes over the whole run."""

        duration = (self.stopped_at or self._clock()) - (self.started_at or 0.0)
        events = list(self.events)
        kinds = self.workload.kinds
        by_kind = {
            kind: dict(sorted(Counter(e["outcome"] for e in events if e["kind"] == kind).items()))
            for kind in kinds
        }
        done = [e for e in events if e["outcome"] != "failed"]
        latency = [e["end"] - e["start"] for e in events]
        waits = [e["lock_wait"] for e in events]
        per_minute = 60.0 / duration if duration > 0 else 0.0
        rows = {}
        for row in self.workload.rows():
            committed = Counter(e["kind"] for e in events if e["row"] == row and e["outcome"] == "committed")
            writes = sum(committed.values())
            rows[str(row)] = {
                "committed": {kind: committed[kind] for kind in kinds},
                "writes": writes,
                "lambda": round(writes / duration, 6) if duration > 0 else None,
                **self.workload.row_state(row),
            }
        return {
            "spec": self.spec.to_dict(),
            "seed": self.seed,
            "seconds": round(duration, 3),
            "transactions": len(events),
            "outcomes": by_kind,
            "committed": sum(1 for e in events if e["outcome"] == "committed"),
            "skipped": sum(1 for e in events if e["outcome"] == "skipped"),
            "failed": sum(1 for e in events if e["outcome"] == "failed"),
            "skipped_share": round(sum(1 for e in done if e["outcome"] == "skipped") / len(done), 4) if done else None,
            "tpm": round(len(done) * per_minute, 3),
            "tpm_by_kind": {
                kind: round(sum(1 for e in done if e["kind"] == kind) * per_minute, 3) for kind in kinds
            },
            "mix_measured": {
                kind: round(sum(1 for e in done if e["kind"] == kind) / len(done), 4) if done else None
                for kind in kinds
            },
            "latency_ms": {
                "p50": _ms(quantile(latency, 0.5)),
                "p90": _ms(quantile(latency, 0.9)),
                "p99": _ms(quantile(latency, 0.99)),
                "max": _ms(max(latency, default=None)),
            },
            "lock_wait_ms": {
                "mean": _ms(sum(waits) / len(waits)) if waits else None,
                "p90": _ms(quantile(waits, 0.9)),
                "max": _ms(max(waits, default=None)),
            },
            "retries": sum(e["retries"] for e in events),
            "retried_transactions": sum(1 for e in events if e["retries"]),
            "sqlstates": dict(sorted(Counter(
                code for e in events for code in e.get("sqlstates", [e["sqlstate"]] if e["sqlstate"] else [])
            ).items())),
            "rows": rows,
        }
