"""Algorithm 1 of the paper, "Observational Equivalence for Agent Workflows".

    run(w)                          Run(f, x, K), lines 1 to 9
        run_workflow(SPECULATE)         the whole function, outside V
        for k in 1..K:
            validate(trace)             the function again, inside V
                it returned:            V commits; return what it returned
                the DBMS aborted V:     validate again, on the same trace
                a deviation at d:       run_workflow(REPAIR, trace, d)
        fail; nothing was published

    RunWorkflow                     lines 10 to 17: one run outside V.
                                    Calls before d take the trace's results,
                                    calls from d on execute
    RunWorkflow._exec_private       lines 18 to 23: a Data call in a
                                    transaction that first replays the run's
                                    Data calls before it, then rolls back
    Validate                        lines 24 to 34: one run in V. Data calls
                                    execute in V; a Reason call takes the
                                    trace's result if its request is the same
                                    byte for byte, else V is rolled back and
                                    this is the deviation

V goes through every call of the workflow. Between its calls the function has
only glue code: it builds the requests, reads the answers and works out what to
return. While every Data call returns in V what the trace has, the glue code
would make the same calls and return the same again, so V skips it and nothing
else (Validate.run_calls). At a result that differs, the glue code has to carry
the new value into the later calls: V begins again and runs the function
(Validate.run).

V, one SERIALIZABLE transaction, holds everything the workflow writes. What
its Data calls return is not compared with the trace: it is current, and it
counts only if a request built from it changed. No LLM is called while a
business transaction is open.

What the settings add, the first two on by default:

    early_validation        the replay before a new Data call is compared with
                            the trace, and a changed result ends the run:
                            repair starts there, without V
                            (RunWorkflow._exec_private)
    skip_read_only          the replay leaves out Data calls that changed
                            nothing (RunWorkflow._exec_private)
    repair_mode = "selective_reuse"
                            a Reason call after the deviation whose request is
                            the one recorded at its position takes the
                            recorded result (RunWorkflow._recorded)

What the algorithm leaves open: the waits after a conflict, the deadline, and
how many workflows of a process have a V open at once.

Crash recovery (Section 3.5). Dory persists nothing. A durable framework
passes its step function, and a call that really executes outside V goes
through it (_through_step), so an execution after a crash gets the results of
the calls that completed before it. V is the framework's transactional step:
what records its completion is a last Data call that the framework's adapter
adds to the function (once.py).
"""

from __future__ import annotations

import dataclasses
import inspect
import logging
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, NoReturn, Optional

from ._binding import BusinessTx, DatabaseBinding
from ._codec import Canonicalizer
from ._config import DoryConfig
from ._errors import (
    CanonicalError,
    CommitOutcomeUnknown,
    Deviated,
    DeviatedEarly,
    DoryError,
    Reason,
    RetryableDbError,
    ReturnedAwaitable,
    VAborted,
)
from ._function import FunctionRun, _run, executing
from ._retry import growing_wait
from ._sqlstate import CONFLICT, CONNECTION_LOST, DEADLOCK
from ._trace import Entry, Trace
from ._types import Call, CallKind, Result, Step

if TYPE_CHECKING:
    import asyncio

logger = logging.getLogger("dory")

SPECULATE, VALIDATE, REPAIR = "SPECULATE", "VALIDATE", "REPAIR"


@dataclass(eq=False)
class Workflow:
    """What one Dory.run runs: the function f with its input x, and what the
    run needs beside them."""

    name: str  # for the log
    input: Any
    function: Callable[[Any], Any]
    step: Optional[Step]  # a durable framework's
    # Where an async function runs outside V; None for a sync one.
    loop: Optional[asyncio.AbstractEventLoop]
    db: DatabaseBinding[Any]
    canon: Canonicalizer
    config: DoryConfig
    places: Optional[threading.BoundedSemaphore]  # max_concurrent_validates
    ends_at: float  # the deadline, by time.monotonic()
    finish: Optional[Callable[[Any], Any]] = None  # Dory.run's
    private_waits: int = 0  # how often a private execution has waited (_wait)
    private_conflicts: int = 0  # and after a conflict that was over
    # Early validation: Data calls whose changed result changed no request in
    # the repair for it (RunWorkflow._no_matter).
    unseen: set[Call] = field(default_factory=set)

    def check_deadline(self, why: str = "") -> None:
        if time.monotonic() >= self.ends_at:
            message = f"not committed within {self.config.deadline_seconds:g} s"
            raise DoryError(Reason.DEADLINE_EXCEEDED, f"{message}; {why}" if why else message)

    @contextmanager
    def place_for_v(self) -> Iterator[None]:
        """One of the process's max_concurrent_validates places, held while V
        is open."""
        if self.places is None:
            self.check_deadline()
            yield
            return
        while not self.places.acquire(timeout=max(self.ends_at - time.monotonic(), 0.0)):
            self.check_deadline("waiting for a place to validate")
        try:
            self.check_deadline()
            yield
        finally:
            self.places.release()

    def event(
        self, phase: str, action: str, call: Optional[Call] = None, detail: str = ""
    ) -> None:
        """What happened, at DEBUG: "Dory refund-1 VALIDATE run in V 3:read_total"."""
        where = f" {call}" if call is not None else ""
        more = f": {detail}" if detail else ""
        logger.debug(f"Dory {self.name} {phase} {action}{where}{more}")


# --- Run(f, x, K) -------------------------------------------------------------


def run(w: Workflow) -> Any:
    """Lines 1 to 9: what the function returned in the V that committed."""
    trace, deviation = run_workflow(w, SPECULATE, Trace(), None)
    aborts = 0
    for k in range(1, w.config.K + 1):
        if deviation is None:  # else early validation found one: that is this attempt
            try:
                value = validate(w, trace)
            except VAborted as exc:
                aborts += 1
                if k < w.config.K:
                    _wait_after_abort(w, exc, aborts)
                continue
            except Deviated as exc:
                trace, deviation = exc.trace, exc
            else:
                logger.debug(f"Dory {w.name} committed in attempt {k}")
                return value
        if k < w.config.K:
            trace, deviation = run_workflow(w, REPAIR, trace, deviation)
    raise DoryError(Reason.ATTEMPTS_EXHAUSTED, f"{w.config.K} attempts to validate failed (K)")


def _wait_after_abort(w: Workflow, exc: VAborted, aborts: int) -> None:
    config = w.config
    delay = growing_wait(
        config.conflict_backoff_seconds, config.conflict_backoff_max_seconds, aborts
    )
    w.event(VALIDATE, f"{exc.sqlstate}: validate again in {delay * 1000:.0f} ms")
    time.sleep(delay)


# --- RunWorkflow(f, x, T, d) and ExecPrivate(e, T) ------------------------------


def run_workflow(
    w: Workflow, phase: str, trace: Trace, deviation: Optional[Deviated]
) -> tuple[Trace, Optional[DeviatedEarly]]:
    """Speculate (no deviation), or repair from the deviation on. Returns the
    run's trace; with early validation the run may end at a deviation of its
    own, which is returned too. That the function raised is not final: it
    read on private transactions, and V decides."""
    d = 0 if deviation is None else deviation.position
    w.event(phase, "run the function" if deviation is None else f"run the function from call {d}")
    this = RunWorkflow(w, phase, trace, d, early=isinstance(deviation, DeviatedEarly))
    try:
        if phase == SPECULATE and w.config.neon_project_id:
            # from ._neon import workspace
            from ._lakebase import workspace

            with workspace(w) as this._branch:
                value, error = this.run()
        else:
            value, error = this.run()
    except DeviatedEarly as exc:
        w.event(phase, f"early repair: deviation at call {exc.position}")
        return this.trace.cut(exc.position, trace), exc
    if error is not None:
        w.event(phase, "the function raised", detail=f"{type(error).__name__}: {error}")
    else:
        this.trace.returned = (value,)
    w.event(phase, "trace complete")
    return this.trace, None


class RunWorkflow(FunctionRun):
    def __init__(self, workflow: Workflow, phase: str, old: Trace, d: int, *, early: bool) -> None:
        super().__init__(workflow)
        self.phase = phase
        self._branch = None
        self._old = old
        self._d = d
        # Early validation: whether an LLM call has returned since the results of
        # this run's Data calls were read, or compared.
        self._check_due = False
        # In an early repair: the Data call it is for, and whether every request
        # so far is the one recorded at its position (_no_matter).
        first = old.at(d) if early else None
        self._early_for = None if first is None else first.call
        self._same_requests = early

    def _recorded(self, call: Call) -> Optional[Entry]:
        entry = self._old.at(call.position)
        same = entry is not None and entry.call == call
        if call.position < self._d:  # line 13
            if entry is not None and same:
                if entry.result is None:
                    return None  # it was cancelled: there is none
                self.event("claim", call)
                return dataclasses.replace(entry, call=call)
            # The function is not deterministic: it went another way than in V.
            self.event("not the trace's call: go on from here", call)
            self._d = call.position
        if call.kind is CallKind.DATA:
            return None
        if entry is not None and not same:  # past the trace's end there is none to differ from
            self._same_requests = False
        if self.workflow.config.repair_mode == "selective_reuse" and entry is not None:
            if entry.holds(call) and entry.result.error is None:  # type: ignore[union-attr]
                self.event("reuse", call, "request unchanged")
                return dataclasses.replace(entry, call=call)
        return None

    # --- executing a call: lines 14 and 15 --------------------------------------

    def _execute(self, call: Call) -> Result:
        """Execute the call: through the framework's step, when it passed one,
        which records the result, or gives the one an execution before a
        crash recorded."""
        step = self.workflow.step
        if step is None:
            return self._perform(call)
        own: list[Result] = []

        def execute() -> dict[str, Any]:
            own.append(self._perform(call))
            return own[0].to_dict()

        recorded = step(call, execute)
        return own[0] if own else self._from_record(call, recorded)

    async def _execute_async(self, call: Call) -> Result:
        step = self.workflow.step
        if step is None:
            return await self._call_llm_async(call)
        own: list[Result] = []

        async def execute() -> dict[str, Any]:
            result = await self._call_llm_async(call)
            overtaken = self._started - call.position - 1
            own.append(dataclasses.replace(result, awaited=True, overtaken=overtaken))
            return own[0].to_dict()

        recorded = await step(call, execute)
        if own:
            return own[0]
        result = self._from_record(call, recorded)
        await self._in_turn(call.position, result)
        return result

    def _from_record(self, call: Call, recorded: dict[str, Any]) -> Result:
        result = Result.from_dict(recorded)
        self._check_due = True  # it is as old as the execution before the crash
        self.event("take recorded result", call, _show(result))
        return result

    def _perform(self, call: Call) -> Result:
        if call.kind is CallKind.REASON:
            return self._call_llm(call)
        result = self._exec_private(call)
        self.event("run outside V", call, _show(result))
        return result

    def _call_llm(self, call: Call) -> Result:
        """No transaction is open here: V is not, and a private one ends
        before its Data call returns. A DoryError is not the LLM's error; it
        ends the workflow."""
        self.workflow.check_deadline()
        self.event("execute", call)
        try:
            with executing(call):
                value = call.callback()
        except DoryError:
            raise
        except Exception as exc:
            return self._called(call, Result(error=_llm_error(exc)))
        if inspect.isawaitable(value):
            raise ReturnedAwaitable(value)
        return self._called(call, Result(self.workflow.canon.result_bytes(value)))

    async def _call_llm_async(self, call: Call) -> Result:
        started = self._awaiting.pop(call.position, None)  # the callback was invoked already
        if started is None:
            self.workflow.check_deadline()
            self.event("execute", call)
        try:
            with executing(call):
                value = await (call.callback() if started is None else started)
        except DoryError:
            raise
        except Exception as exc:
            return self._called(call, Result(error=_llm_error(exc)))
        return self._called(call, Result(self.workflow.canon.result_bytes(value)))

    def _called(self, call: Call, result: Result) -> Result:
        self._check_due = True
        self.event("result", call, _show(result))
        return result

    def _exec_private(self, call: Call) -> Result:
        """Lines 18 to 23: in a new SERIALIZABLE transaction execute this
        run's Data calls before the call, so that it sees the run's own
        writes, then the call, and roll back.

        A conflict or a timing error is no result: the transaction is run
        again, after a wait, until it goes through or the deadline passes.

        With skip_read_only the Data calls known to have left nothing
        in their transaction are not replayed; one of which that is not
        known, as after V gave its result, is replayed and measured.

        Early validation (Section 5.2) is part of the replay: what each Data
        call returns there is compared with the trace. In repair mode the run
        ends at the first one that changed, and repair starts at it; observe
        only logs. The first Data call after an LLM call replays the read-only
        calls too: theirs are the results that go stale while the LLM thinks.
        It does so until they are compared. A transaction that meets a conflict
        after that, at the call itself, is run again without them: with them it
        would be as long each time, and the longer it is the likelier it meets
        the next conflict."""
        w = self.workflow
        if self._branch is not None:
            return self._branch(call)
        early, skip = w.config.early_validation != "off", w.config.skip_read_only
        read_only = not skip or (early and self._check_due)  # whether they are replayed
        why = ""
        while True:
            w.check_deadline(why)
            entries = self.trace.data_calls()
            measure: set[int] = set()
            if skip:
                if not read_only:
                    entries = [e for e in entries if e.result is None or e.result.left is not False]
                measure = {
                    e.call.position for e in entries if e.result is None or e.result.left is None
                }
                measure.add(call.position)
            replayed: list[Result] = []
            changed: list[tuple[Entry, Result]] = []

            def stop(n: int, now: Result) -> bool:
                if n == len(entries):
                    return False
                replayed.append(now)
                if not early or now == entries[n].result or entries[n].call in w.unseen:
                    return False
                changed.append((entries[n], now))
                return w.config.early_validation == "repair" and not self._no_matter(entries[n].call)

            conflict: Optional[RetryableDbError] = None
            try:
                results = w.db.run_private(
                    [*(e.call for e in entries), call], measure, stop if entries else None
                )
            except RetryableDbError as exc:
                conflict = exc
            for entry, now in zip(entries, replayed):
                if entry.call.position in measure and entry.result is not None:
                    # What it left, measured now, goes into the trace.
                    self.trace.change(
                        entry.call.position, result=dataclasses.replace(entry.result, left=now.left)
                    )
            if conflict is None:
                break
            if skip and read_only and len(replayed) == len(entries):
                if entries:
                    self._checked(call, len(replayed), changed)
                read_only = False
            why = f"{call} outside V: {conflict}"
            self._wait(call, conflict.sqlstate)
        if read_only:
            self._check_due = False
        if early and entries:
            self._checked(call, len(replayed), changed)
        return results[-1]

    def _checked(self, call: Call, replayed: int, changed: list[tuple[Entry, Result]]) -> None:
        """What early validation found in the replay before call."""
        w = self.workflow
        self.event("early check", call, f"{replayed - len(changed)} calls match")
        for entry, now in changed:
            was = "" if entry.result is None else _show(entry.result)
            self.event("early miss", entry.call, f"recorded {was}, now {_show(now)}")
        if w.config.early_validation != "repair":
            return
        for entry, _ in changed:
            if not self._no_matter(entry.call):
                raise DeviatedEarly(entry.call.position)
            self.event("changed no request: go on", entry.call)
            w.unseen.add(entry.call)

    def _no_matter(self, changed: Call) -> bool:
        """Whether this run is the repair for that call and every request in
        it was the recorded one all the same: the change does not reach the
        LLM (a new ID, a count the code keeps to itself), and a repair would
        only find it changed again, until the K attempts are used up. The
        call is then not compared any more until V has had its turn."""
        return self._same_requests and changed == self._early_for

    def _wait(self, call: Call, sqlstate: str) -> None:
        """After a private execution met a conflict or a timing error. What
        it ran into is usually still there: a lock still held, a row another
        transaction is still writing. At once it would fail again, and when
        many workflows want one row, their retries keep the one that has it
        from finishing. So it waits, outside_v_lock_backoff_seconds after the
        first such error and twice as long after each further one of this
        Dory.run, up to outside_v_lock_backoff_max_seconds. The count does not
        start again when an execution goes through: that the call ran outside
        V does not mean the workflow can commit. A deadlock's victim does not
        wait: the database has ended the deadlock. Where a conflict is over
        when it is reported (DatabaseBinding.conflicts_are_over), it waits as
        V does after one, and has a count of its own."""
        if sqlstate == DEADLOCK:
            self.event(f"{sqlstate} outside V, try again", call)
            return
        w = self.workflow
        if sqlstate in CONFLICT and w.db.conflicts_are_over:
            w.private_conflicts += 1
            delay = growing_wait(
                w.config.conflict_backoff_seconds,
                w.config.conflict_backoff_max_seconds,
                w.private_conflicts,
            )
        else:
            w.private_waits += 1
            delay = growing_wait(
                w.config.outside_v_lock_backoff_seconds,
                w.config.outside_v_lock_backoff_max_seconds,
                w.private_waits,
            )
        self.event(f"{sqlstate} outside V, wait {delay * 1000:.0f} ms", call)
        time.sleep(min(delay, max(w.ends_at - time.monotonic(), 0.0)))
        self._check_due = True


# --- Validate(f, x, T) ----------------------------------------------------------


def validate(w: Workflow, trace: Trace) -> Any:
    """Lines 24 to 34. Returns what the function returned, V committed;
    raises VAborted or Deviated, V rolled back. An exception the function
    raises in V is the workflow's own: V is rolled back, and the caller gets
    the exception.

    V first goes through the trace's calls and skips only the glue code
    between them. When a Data call returns something else, or when the
    function raised outside V, the glue code counts, and V runs the function."""
    with w.place_for_v():
        if trace.returned is not None:
            try:
                return _in_v(w, trace, Validate.run_calls)
            except _AnotherResult:
                w.event(VALIDATE, "another result: roll back V")
        return _in_v(w, trace, Validate.run)


def _in_v(
    w: Workflow, trace: Trace, run: Callable[[Validate], tuple[Any, Optional[BaseException]]]
) -> Any:
    """One V, from its begin to its commit or rollback, and run in it."""
    w.event(VALIDATE, "begin V")
    w.unseen.clear()
    try:
        v = w.db.begin(calls=[entry.call for entry in trace.data_calls()])
    except RetryableDbError as exc:
        raise VAborted(exc.sqlstate) from exc
    this = Validate(w, trace, v)
    try:
        value, error = run(this)
        if error is not None:
            w.event(VALIDATE, "the function raised", detail=f"{type(error).__name__}: {error}")
            raise error
        w.event(VALIDATE, "commit")
        _commit(w, v)
        return value
    except Deviated as exc:
        exc.trace = this.trace.cut(exc.position, trace)
        raise
    finally:
        w.db.rollback(v)  # unless it has ended


def _commit(w: Workflow, v: BusinessTx) -> None:
    """Commit V. When the connection is lost before the answer comes, ask the
    database what became of V before anything else runs."""
    try:
        w.db.commit(v)
    except CommitOutcomeUnknown as exc:
        w.event(VALIDATE, "commit acknowledgement lost: resolving")
        committed = w.db.has_committed(v)
        if committed is None:
            raise DoryError(
                Reason.UNKNOWN_OUTCOME, "the connection was lost at COMMIT, and V's outcome with it"
            ) from exc
        w.event(VALIDATE, "resolved: V committed" if committed else "resolved: V did not commit")
        if not committed:
            raise VAborted(CONNECTION_LOST) from exc


class _AnotherResult(Exception):
    """A Data call returned in V something else than the trace has."""


class Validate(FunctionRun):
    phase = VALIDATE
    in_v = True

    def __init__(self, workflow: Workflow, trace: Trace, v: BusinessTx) -> None:
        super().__init__(workflow)
        self._old = trace
        self._v = v

    def run_calls(self) -> tuple[Any, Optional[BaseException]]:
        """Lines 26 to 33 without the glue code. V's own work is all done here:
        every Data call is executed in V, in order, every Reason call takes its
        recorded result, and V commits. What is skipped is only the function's
        code between the calls. It is deterministic (A1), so as long as each
        Data call returns what the trace has, it would make the very calls the
        trace has, with the same requests, and return what it returned outside
        V. At the first Data call that returns something else this raises
        _AnotherResult: the glue code has to run."""
        returned = self._old.returned
        assert returned is not None
        token = _run.set(self)
        try:
            for i in range(len(self._old)):
                entry = self._old[i]
                if entry.call.kind is CallKind.DATA:  # line 31
                    entry = Entry(entry.call, self._execute(entry.call))
                    self._data_calls += 1
                    if entry.result != self._old[i].result:
                        raise _AnotherResult
                else:  # line 28: the same results so far, so the same request
                    self.event("take recorded output", entry.call)
                self.trace.add(entry)
        finally:
            _run.reset(token)
        self._started = len(self.trace)
        self.event("every Data call returned the same, the glue code is skipped")
        return self._ended(lambda: self._here(lambda: self._finish(returned[0])))

    def _recorded(self, call: Call) -> Optional[Entry]:
        """Lines 28 to 30. The request is the whole observation: the same
        call is at the same position, and its input is equal byte for byte."""
        if call.kind is CallKind.DATA:
            return None
        i = call.position
        entry = self._old[i] if i < len(self._old) else None
        if entry is None or entry.call != call:
            was = "no call recorded" if entry is None else _difference(entry.call, call)
            self.event("request changed", call, was)
            self._no_result(i)
        self.event("take recorded output", call)
        return dataclasses.replace(entry, call=call)

    def _no_result(self, position: int) -> NoReturn:
        """A deviation. V is rolled back, and that is confirmed, before
        repair may call an LLM."""
        self.event(f"deviation at call {position}: roll back V")
        self.workflow.db.rollback_confirmed(self._v)
        raise Deviated(position)

    def _execute(self, call: Call) -> Result:
        """Line 31: a Data call, in V. That it returns something else than
        the trace has is logged, and no deviation."""
        try:
            result = self.workflow.db.run_in_savepoint(self._v, call)
        except RetryableDbError as exc:
            self.workflow.db.rollback(self._v)
            raise VAborted(exc.sqlstate) from exc
        self.event("run in V", call)
        was = self._old.at(call.position)
        if was is not None and was.holds(call) and was.result != result:
            assert was.result is not None
            self.event("changed", call, f"recorded {_show(was.result)}, now {_show(result)}")
        return result


# --- for the log, and an LLM call's error ----------------------------------------


def _show(result: Result, limit: int = 120) -> str:
    if result.output is not None:
        text = result.output.decode("utf-8", "replace")
    else:
        text = f"error {result.error}"
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _difference(was: Call, now: Call, limit: int = 60) -> str:
    """Where two calls at one position differ."""
    if (was.kind, was.name) != (now.kind, now.name):
        return f"recorded {was}"
    a, b = was.input_bytes, now.input_bytes
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    start = max(i - 20, 0)
    old, new = (x[start : start + limit].decode("utf-8", "replace") for x in (a, b))
    return f"recorded ...{old}..., now ...{new}..."


def _llm_error(exc: BaseException) -> CanonicalError:
    text = str(exc).strip()
    return CanonicalError(
        category=type(exc).__name__,
        sqlstate=None,
        constraint=None,
        object_name=None,
        message=text.splitlines()[0] if text else type(exc).__name__,
    )
