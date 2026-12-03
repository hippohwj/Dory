"""
hybrid-ol: the hybrid Task 8 (task 8's agents with b_oltp's OLTP
transactions beside them, on the same database) with both loads open
loop: requests and transactions are sent at a fixed rate, a fixed number
per unit of time, so when one arrives is set by the settings alone, never
by when the ones before it ended.

Everything of it is in new files; the hybrid as it was (b_oltp.py,
task8_b_oltp.py, task8_common.run_workers, task8_compare and its b_oltp
stages) is not changed and runs as before. install() points
task8_common.run_workers at this module's in the running process only, as
task8_history and task8_correctness do; task8_hybrid_ol_method installs
and then runs a method's unchanged module, and task8_hybrid_ol_compare is
the runner.

The agents' requests

- The manifest is task 8's (task8_common.make_manifest), so a point has
  the requests, dates and groups the closed loop has; worker_id and
  task_number only name a request.
- The requests arrive in the order (task_number, worker_id), the order in
  which the closed loop roughly starts them, at a fixed rate: `rate`
  requests a second, one every 1 / rate seconds, the first at the release
  (arrivals()).
- Every request has a thread of its own, made before the release; it
  sleeps until its arrival and starts then, whatever else is running. So
  the requests in flight are not limited, and at most all are: the pools
  are sized for task8_common.MAX_WORKERS, which is the most requests a
  run may have.
- A request's deadline counts from its arrival, and so does its latency
  (end - arrival). Its record is task 8's with `arrival` added; `start`
  is when it really started.

The OLTP transactions (OpenRunner)

- The settings are b_oltp's: threads, think and mix. A thread is now an
  arrival stream that sends one transaction every think seconds, and the
  streams send in turn, so the transactions arrive at a fixed rate: one
  every think / threads seconds, the first at the release (16 streams
  and 15 s: 64 a minute). Stream i's k-th transaction is drawn (kind,
  row, parameters) from the random sequences b_oltp's thread i uses: with
  one seed it is the transaction the closed loop's thread i runs k-th,
  and it arrives at the same time under every method.
- One thread, the dispatcher, hands each transaction to its row at its
  arrival. A row has a queue, a thread and a connection of its own: its
  transactions run one at a time in the order they arrived, so, as in
  b_oltp, two OLTP transactions never conflict with each other, and one
  never waits for a thread or a connection. A row whose transaction waits
  for an agent's lock holds up only its own queue.
- A transaction is b_oltp's (b_oltp.transaction: 40001 and 40P01 retried
  three times) on task8_b_oltp's workload.
- Stop (when the last request ends): no more arrivals, a running
  transaction completes, and what is still queued is not executed but
  recorded as `unfinished`.
- Latency is end - planned arrival: the wait in the row's queue, lock
  waits and retries included; an unfinished transaction counts with the
  time it had waited at the stop. A late dispatcher cannot shorten it,
  and each event records how late it was (lag).

Records. An OLTP event has b_oltp's fields: thread (the stream), sequence,
kind, row, start (the planned arrival), end, lock_wait (arrival to the
transaction's begin), outcome (also `unfinished`), retries, sqlstate,
params and the workload's own; and lag and ahead (the row's transactions
in the system when it arrived). The run's b_oltp summary keeps b_oltp's
fields, over the transactions that ran, so task8_b_oltp's check and
task8_compare's lines read it as they read the closed loop's, and adds
`open`: offered and offered_tpm (the arrivals), unfinished, latency_ms
(mean and p95 over every arrival), queue_ms, queue_max and lag_ms. The
run adds `hybrid_ol`: the rate, the requests, the last arrival, the most
requests in flight and how late the requests started.
"""

from __future__ import annotations

import contextlib
import math
import os
import queue
import random
import threading
import time
from typing import Any, Callable, Hashable, Iterator

import sqlalchemy as sa

from premise_bench import b_oltp
from premise_bench import task8_b_oltp
from premise_bench import task8_common as common


RATE_ENV = "TASK8_HYBRID_OL_RATE"


# ============================================================
# The agents' arrivals
# ============================================================

def check_rate(rate: Any) -> float:
    """The agents' arrival rate, requests a second; ValueError says what is wrong."""

    try:
        value = float(rate)
    except (TypeError, ValueError):
        raise ValueError(f"arrival rate {rate!r}: a positive number of requests a second") from None
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"arrival rate {rate!r}: a positive number of requests a second")
    return value


def rate_from_env(environ: Any = os.environ) -> float:
    given = environ.get(RATE_ENV)
    if given is None:
        raise ValueError(f"{RATE_ENV} is not set: the agents' arrival rate, requests a second")
    return check_rate(given)


def arrival_order(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """The requests in the order they arrive: every worker's first task, then the second, ..."""

    return sorted(manifest["requests"], key=lambda r: (r["task_number"], r["worker_id"]))


def arrivals(manifest: dict[str, Any], rate: float) -> dict[str, float]:
    """
    Each request's arrival, seconds after the release: a fixed `rate`
    requests a second, one every 1 / rate seconds, the first at the
    release (so every manifest of that size has the same arrival times).
    """

    rate = check_rate(rate)
    return {req["request_id"]: number / rate for number, req in enumerate(arrival_order(manifest))}


# ============================================================
# The OLTP transactions
# ============================================================

def stream_sequences(seed: int, stream: int) -> dict[str, random.Random]:
    """A stream's random sequences: the ones b_oltp.Runner gives its thread of that number."""

    return {name: random.Random(f"b_oltp:{seed}:{stream}:{name}") for name in b_oltp.STREAMS}


def oltp_interval(streams: int, think: float) -> float:
    """Seconds between two OLTP arrivals: the streams send in turn, each one transaction every think seconds."""

    return think / streams


def oltp_arrival(number: int, streams: int, think: float) -> tuple[float, int, int]:
    """The number-th OLTP arrival of a run (from 0): (seconds after the release, stream, the stream's sequence)."""

    return number * oltp_interval(streams, think), number % streams, number // streams


def planned_arrivals(streams: int, think: float, horizon: float) -> list[tuple[float, int, int]]:
    """Every OLTP arrival up to horizon, in time order: (seconds after the release, stream, sequence)."""

    planned = []
    while streams and (arrival := oltp_arrival(len(planned), streams, think))[0] <= horizon:
        planned.append(arrival)
    return planned


def _ms(seconds: float | None) -> float | None:
    return None if seconds is None else round(seconds * 1000, 3)


class OpenRunner(b_oltp.Runner):
    """
    b_oltp's runner, open loop: its threads' loops are replaced by a
    dispatcher that sends the streams' transactions at a fixed rate
    (oltp_arrival) and by a thread per row that runs the row's
    transactions in the order they arrived. prepare(), start(), stop() and
    summary() are used as b_oltp.Runner's are.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.unfinished: list[dict[str, Any]] = []
        self.offered = 0
        self.cut_at: float | None = None  # when stop() was asked for
        self._rows: list[Hashable] = list(self.workload.rows())
        self._inboxes: dict[Hashable, queue.SimpleQueue] = {row: queue.SimpleQueue() for row in self._rows}
        self._inside: dict[Hashable, int] = {row: 0 for row in self._rows}  # queued or running, per row
        self._queue_max = 0
        self._dispatcher: threading.Thread | None = None

    # The run

    def prepare(self) -> None:
        """Connect every row's thread and start it and the dispatcher, waiting for start()."""

        for row in self._rows:
            self._connections.append(self.engine.connect())
        for row, conn in zip(self._rows, self._connections):
            thread = threading.Thread(target=self._row, args=(row, conn), name=f"b_oltp-row-{row}", daemon=True)
            self._threads.append(thread)
            thread.start()
        self._dispatcher = threading.Thread(target=self._dispatch, name="b_oltp-dispatch", daemon=True)
        self._dispatcher.start()

    def stop(self) -> None:
        """No more arrivals; running transactions complete, queued ones are recorded as unfinished."""

        if self.cut_at is None:
            self.cut_at = self._clock()
        self._stop.set()
        self._go.set()  # a run that never started
        if self._dispatcher is not None:
            self._dispatcher.join()  # before the rows are told to end: nothing arrives after that
        for inbox in self._inboxes.values():
            inbox.put(None)
        super().stop()

    def _dispatch(self) -> None:
        streams, think, kinds = self.spec.threads, self.spec.think, self.workload.kinds
        rng = [stream_sequences(self.seed, n) for n in range(streams)]
        number = 0
        self._go.wait()
        try:
            while streams and not self._stop.is_set():
                at, n, sequence = oltp_arrival(number, streams, think)
                if self._stop.wait(max(0.0, self.started_at + at - self._clock())):
                    break
                number += 1
                kind = rng[n]["kind"].choices(kinds, weights=self._weights)[0]
                row, fields, params = self.workload.draw(kind, rng[n]["row"], rng[n]["params"], rng[n]["step"])
                with self._lock:
                    item = {
                        "thread": n, "sequence": sequence, "kind": kind, "row": row,
                        "fields": fields, "params": params, "at": at,
                        "lag": max(0.0, self._clock() - self.started_at - at),
                        "ahead": self._inside[row],
                    }
                    self.offered += 1
                    self._waiting += 1
                    self._queue_max = max(self._queue_max, self._inside[row])
                    self._inside[row] += 1
                self._inboxes[row].put(item)
        except Exception as e:  # a bug, not a database error: the run fails at stop()
            with self._lock:
                self._errors.append(f"dispatcher: {type(e).__name__}: {e}")

    def _row(self, row: Hashable, conn: sa.Connection) -> None:
        inbox = self._inboxes[row]
        self._go.wait()
        try:
            while True:
                item = inbox.get()
                if item is None:
                    break
                arrived = self.started_at + item["at"]
                if self._stop.is_set():
                    with self._lock:
                        self._waiting -= 1
                        self._inside[row] -= 1
                        self.unfinished.append(self._event(item, arrived, self.cut_at, self.cut_at, "unfinished"))
                    continue
                with self._lock:
                    self._waiting -= 1
                    self._running += 1
                began = self._clock()
                outcome, retries, codes = b_oltp.transaction(
                    conn, lambda c: self.workload.execute(c, item["kind"], row, item["params"]),
                    code_of=self._code_of,
                )
                if outcome is not None and outcome.outcome == "committed":
                    self.workload.committed(item["kind"], row, outcome)
                ended = self._clock()
                with self._lock:
                    self._running -= 1
                    self._inside[row] -= 1
                    self.events.append(self._event(
                        item, arrived, began, ended, "failed" if outcome is None else outcome.outcome,
                        retries, codes, {} if outcome is None else outcome.fields,
                    ))
        except Exception as e:  # a bug, not a database error: the run fails at stop()
            with self._lock:
                self._errors.append(f"row {row}: {type(e).__name__}: {e}")

    def _event(
        self,
        item: dict[str, Any],
        arrived: float,
        began: float,
        ended: float,
        outcome: str,
        retries: int = 0,
        codes: list[str | None] | None = None,
        fields: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """A transaction's event, with b_oltp's fields in b_oltp's order, then lag and ahead."""

        codes = codes or []
        return {
            "thread": item["thread"],
            "sequence": item["sequence"],
            "kind": item["kind"],
            "row": item["row"],
            **item["fields"],
            "start": round(item["at"], 6),
            "end": round(self._since(max(ended, arrived)), 6),
            "lock_wait": round(max(began - arrived, 0.0), 6),
            "outcome": outcome,
            "retries": retries,
            "sqlstate": codes[-1] if codes else None,
            **({"sqlstates": codes} if len(codes) > 1 else {}),
            "params": item["params"],
            **(fields or {}),
            "lag": round(item["lag"], 6),
            "ahead": item["ahead"],
        }

    # The summary

    def arrived(self) -> list[dict[str, Any]]:
        """Every arrival's event, by arrival: the transactions that ran and the unfinished ones."""

        return sorted([*self.events, *self.unfinished], key=lambda e: (e["start"], e["thread"]))

    def summary(self) -> dict[str, Any]:
        """b_oltp's summary over the transactions that ran, and `open`: the arrivals, the queues and the lag."""

        result = super().summary()
        everything = self.arrived()
        window = (self.cut_at if self.cut_at is not None else self._clock()) - (self.started_at or 0.0)
        latency = [e["end"] - e["start"] for e in everything]
        waits = [e["lock_wait"] for e in everything]
        lags = [e["lag"] for e in everything]

        def mean(values: list[float]) -> float | None:
            return sum(values) / len(values) if values else None

        result["open"] = {
            "offered": len(everything),
            "offered_tpm": round(len(everything) * 60.0 / window, 3) if window > 0 else 0.0,
            "unfinished": len(self.unfinished),
            "latency_ms": {"mean": _ms(mean(latency)), "p95": _ms(b_oltp.quantile(latency, 0.95))},
            "queue_ms": {
                "mean": _ms(mean(waits)),
                "p95": _ms(b_oltp.quantile(waits, 0.95)),
                "max": _ms(max(waits, default=None)),
            },
            "queue_max": self._queue_max,
            "lag_ms": {"mean": _ms(mean(lags)), "max": _ms(max(lags, default=None))},
        }
        return result


def prepare_oltp(manifest: dict[str, Any], spec: dict[str, Any]) -> OpenRunner:
    """
    The run's OLTP runner on task 8's workload, its rows connected and
    waiting for start() (before the release): task8_b_oltp.prepare with
    the open-loop runner and a connection per row. spec is b_oltp's
    threads, think and mix (the price ladder only).
    """

    checked = b_oltp.Spec.from_dict(spec, task8_b_oltp.KINDS)
    workload = task8_b_oltp.Task8Workload(manifest)
    made = sa.create_engine(
        common.database_url(common.TASK8_DATABASE),
        pool_size=max(len(workload.rows()), 1),
        max_overflow=0,
        isolation_level=task8_b_oltp.ISOLATION,
    )
    with made.connect() as conn:
        workload.prepare(conn)
    runner = OpenRunner(checked, workload, made, seed=manifest["seed"], code_of=task8_b_oltp.CODE_OF)
    runner.prepare()
    return runner


# ============================================================
# The harness
# ============================================================

def open_workers(
    manifest: dict[str, Any],
    execute: Callable[[dict[str, Any]], dict[str, Any]],
    rate: float,
    deadline: float = common.DEADLINE_SECONDS,
    retry_units: str | None = None,
    b_oltp: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    task8_common.run_workers, open loop: a thread per request, all released
    together; each sleeps until its arrival (arrivals(manifest, rate)) and
    runs its request then, under a deadline that counts from the arrival.
    execute(req) runs one logical request and returns task8_body's result.

    The records are run_workers', with arrival (planned, seconds after the
    release) and latency from the arrival. Besides run_workers' fields the
    outcome holds hybrid_ol: the rate, the requests, the last arrival, the
    most requests in flight and how late the requests started. b_oltp
    (threads, think, mix) runs the OLTP transactions open loop beside them
    (prepare_oltp): released with the requests, stopped when the last
    request ends; the outcome then holds b_oltp's summary with `open` and,
    as events, every arrival's event.
    """

    from concurrent.futures import ThreadPoolExecutor

    requests = arrival_order(manifest)
    if not 1 <= len(requests) <= common.MAX_WORKERS:
        raise ValueError(
            f"{len(requests)} requests: an open-loop run has at most {common.MAX_WORKERS}, "
            "which the pools are sized for (every request may be in flight)"
        )
    times = arrivals(manifest, rate)

    common.install_instrumentation()
    common.reset_pool_stats()
    if common.LLM.backend != "scripted":
        common.llm_client()  # made (fake: its server started) before the release, not in a first call
    oltp = None
    if b_oltp is not None:
        oltp = prepare_oltp(manifest, b_oltp)
        common.RECORD_SEARCH_PRICE = True
    released: list[float] = []

    def release() -> None:
        released.append(time.monotonic())
        common._release[0] = released[0]
        if oltp is not None:
            oltp.start(at=released[0])

    barrier = threading.Barrier(len(requests), action=release)
    records: list[dict[str, Any]] = []
    lock = threading.Lock()  # records, flight
    flight = {"now": 0, "most": 0}

    def one(req: dict[str, Any]) -> None:
        barrier.wait()
        arrival = times[req["request_id"]]
        due = released[0] + arrival
        wait = due - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        with common._executions_lock:
            common._trace.pop(req["request_id"], None)
        with lock:
            flight["now"] += 1
            flight["most"] = max(flight["most"], flight["now"])
        started = time.monotonic()
        try:
            with common.request_deadline(max(deadline - (started - due), 0.0)), \
                    common.request_context(req["request_id"]):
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
            with lock:
                flight["now"] -= 1
        finished = time.monotonic()
        record = {
            **result,
            "worker_id": req["worker_id"],
            "task_number": req["task_number"],
            "target_group": req["target_group"],
            "arrival": arrival,
            "start": started - released[0],
            "end": finished - released[0],
            "latency": finished - due,
            "reasoning": common.reasoning_executions(req["request_id"]),
            "tool_attempts": common.tool_attempts(req["request_id"]),
        }
        events = common.request_trace(req["request_id"])
        record.update(common.trace_summary(events, retry_units))
        if common.LLM.backend != "scripted":
            record["model_usage"] = common.model_usage(events)
        record["trace"] = events
        with lock:
            records.append(record)

    try:
        with ThreadPoolExecutor(max_workers=len(requests)) as pool:
            for future in [pool.submit(one, req) for req in requests]:
                future.result()
    finally:
        if oltp is not None:
            common.RECORD_SEARCH_PRICE = False
            try:
                oltp.stop()
            finally:
                oltp.engine.dispose()

    order = {req["request_id"]: i for i, req in enumerate(manifest["requests"])}
    records.sort(key=lambda r: order[r["request_id"]])
    late = [r["start"] - r["arrival"] for r in records]
    outcome: dict[str, Any] = {
        "records": records,
        "batch_seconds": max((r["end"] for r in records), default=0.0),
        "pools": common.pool_stats(),
        "hybrid_ol": {
            "rate": check_rate(rate),
            "requests": len(requests),
            "last_arrival": round(max(times.values()), 6),
            "max_in_flight": flight["most"],
            "start_lag_seconds": {
                "mean": round(sum(late) / len(late), 6),
                "max": round(max(late), 6),
            },
        },
    }
    if oltp is not None:
        outcome["b_oltp"] = {**task8_b_oltp.summary(oltp, common.REASONING_SECONDS), "events": oltp.arrived()}
    return outcome


def run_workers(
    manifest: dict[str, Any],
    execute: Callable[[dict[str, Any]], dict[str, Any]],
    deadline: float = common.DEADLINE_SECONDS,
    retry_units: str | None = None,
    b_oltp: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """task8_common.run_workers while the family is installed: open_workers at the installed rate."""

    if _installed["rate"] is None:
        raise RuntimeError("task8_hybrid_ol is not installed")
    return open_workers(manifest, execute, _installed["rate"], deadline, retry_units, b_oltp=b_oltp)


# ============================================================
# Install
# ============================================================

_installed: dict[str, Any] = {"rate": None, "saved": {}}


def install(rate: float | None = None, environ: Any = os.environ) -> None:
    """
    Point task8_common.run_workers at the family's, at `rate` requests a
    second (TASK8_HYBRID_OL_RATE by default), in this process only;
    uninstall() puts task 8's back.
    """

    if _installed["rate"] is not None:
        raise RuntimeError(f"already installed at rate {_installed['rate']:g}")
    rate = rate_from_env(environ) if rate is None else check_rate(rate)
    _installed["saved"] = {"run_workers": common.run_workers}
    common.run_workers = run_workers
    _installed["rate"] = rate


def uninstall() -> None:
    for name, value in _installed["saved"].items():
        setattr(common, name, value)
    _installed["saved"] = {}
    _installed["rate"] = None


@contextlib.contextmanager
def installed(rate: float) -> Iterator[None]:
    install(rate)
    try:
        yield
    finally:
        uninstall()
