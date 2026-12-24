"""One attempt of a Dory workflow (design §4.1): prepare, then validate and
repair in turn until validate commits.

    memo = attempt.prepare()                       # run the function outside V
    while True:
        result = attempt.validate(memo)            # run it in V, a short SERIALIZABLE transaction
        if it committed: done
        memo = attempt.repair(result.memo, result.step_id)      # run it outside V again

All three phases run the workflow function from the top. It calls two kinds
of step, and Dory handles each call:

    db step       SQL on the business database. In prepare and repair it runs
                  outside V, in a transaction that is rolled back; in
                  validate in a savepoint of V; never in a database
                  transaction of its own that commits.
    compute step  no database access, usually one model call. It executes
                  with no database transaction open.

Each run writes its calls and their results into a memo of its own
(_memo.py). The phases differ only in where a call's result comes from:

                  db step                          compute step
    prepare       executes outside V               executes
    validate      executes in V                    the memo's result for the same call;
                                                   none: a deviation, V ends
    repair at d
      before d    the memo's result                the memo's result
      from d on   executes outside V               the memo's result for the same call;
                                                   none, or an error: executes

With repair_mode "prefix" a compute step past the first changed request
executes even when its own request is unchanged.

A host that makes workflows durable is given a record of every step prepare
and repair complete. After a crash the prepare of the new execution takes the
recorded results of the calls it makes, and executes from the first call that
had not completed (_records.py); validate and repair are as always.

A call is the same when its position in the run, its step, version and
canonical input are, the input byte for byte: for a model call that is the
whole request. So what decides whether V commits is what the compute steps
are asked, not what the database returned. A db step may give another result
in V than in the run before; as long as every request built from it stays
the same, the recorded answers are the ones the steps would be asked for
again, and V commits, with the writes and the output its own run made from
the data V read.

validate opens V and runs the function in it. At the first compute step the
memo has no result for (d), V is rolled back and the function's run ends.
The memo of that run holds the calls before d with V's results, and past
them, as its tail, the entries of the memo it was checked against. repair
starts from it: the calls before d take V's results, and the function goes
on from d, asking a compute step again only when its request changed.

Outside V each db step runs in a new SERIALIZABLE database transaction that
first re-executes this run's earlier db steps, so it sees the run's own
writes, and is then rolled back (§4.5). With the setting replay_writers_only
it leaves out the earlier steps that wrote nothing. With early_validation it
compares what the earlier steps return now with the memo, and a run whose data
others changed is repaired at once, without V (_check_early). Every business
transaction Dory opens is SERIALIZABLE; V differs only in that it commits.

While an attempt runs it is the current attempt (current_attempt()). The
host sends each step call the workflow function makes to it, through
run_db_step and run_compute_step in _runtime. What ends a run early, a
DoryError raised by a step call or a refused operation, or one of Dory's
signals (a deviation or a conflict in V, an early end outside it), ends it
even when the function catches it: every later step call of the run raises
it again, and the run ends with it (§3.1).

An async workflow function runs on its event loop (WorkflowSpec.loop) in
prepare and repair, while the attempt waits for it in its own thread. In V
it runs on an event loop of its own in the attempt's thread, where V's SQL
runs: a statement that waits for a lock holds up no other workflow, such as
the one that has the lock. Its async compute steps may run concurrently, as
a parallel group (§3.3): a step call gets its step ID when it starts, and
asyncio starts the tasks of asyncio.gather or a TaskGroup in the order they
were created, so the members are numbered the same way in every run. Its
entry is reserved then and filled when the step returns. A recorded result
is there at once, so it is handed out only when as many steps have started
as had when the step returned before (_in_turn): the steps after a member
then come in the same order again. db steps are sync functions: each runs to
its end before the next call starts, so they run one at a time, in the order
of their step IDs, and each sees the writes of the ones before it. A run ends
when the function has returned and every step it started has finished. Step
calls from another thread are refused.
"""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import inspect
import logging
import threading
import time
from collections.abc import Awaitable, Coroutine, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Callable, NoReturn, Optional, TypeVar, Union

from ._backoff import growing_wait
from ._binding import CONFLICT, LOCK_TIMEOUT, BusinessTx, DatabaseBinding, StepRunner
from ._codec import Canonicalizer
from ._config import DoryConfig
from ._contract import step_version
from ._errors import (
    DoryError,
    DorySignal,
    CanonicalError,
    CommitOutcomeUnknown,
    ComputeStepError,
    EarlyDeviation,
    EarlyEnd,
    Reason,
    RequestChanged,
    RetryableDbError,
    StepError,
    ValidationConflict,
)
from ._memo import Memo, MemoEntry
from ._records import RecordedSteps
from ._status import BudgetKind, WorkflowStatusManager
from ._types import (
    DoryStepOptions,
    DbStepInvoker,
    Invocation,
    Outcome,
    RetryPolicy,
    StepCall,
    StepKey,
    StepKind,
    StepResult,
    WorkflowExecution,
    WorkflowSpec,
    WorkflowStatus,
)

R = TypeVar("R")

logger = logging.getLogger(__name__)

# Savepoint taken when V begins; a business error rolls back to it (§8.4).
VALIDATE_START = "dory_validate_start"

PREPARE, VALIDATE, REPAIR = "PREPARE", "VALIDATE", "REPAIR"

# How long a recorded result waits for its turn while no step starts (_in_turn).
SETTLE_SECONDS = 0.1

# The attempt running in this context, set by Attempt.entered().
_current: ContextVar[Optional[Attempt]] = ContextVar("dory_attempt", default=None)

# The step whose function runs in this context (thread or asyncio task):
# a step call from inside it is refused, and stable_id derives from its key.
_executing: ContextVar[Optional[StepCall]] = ContextVar("dory_executing", default=None)


def current_attempt() -> Optional[Attempt]:
    return _current.get()


def executing_step() -> Optional[StepCall]:
    return _executing.get()


class Repeats:
    """Counts how often a step deviated with the same input, where a limit
    has to end it (max_step_deviations, or a database that cannot tell
    whether others committed, _progress.py)."""

    def __init__(self, limit: Optional[int]) -> None:
        self._limit = limit
        self._counts: dict[tuple[str, bytes], int] = {}

    def reached(self, call: StepCall) -> bool:
        """Count one more deviation of call; whether that reaches the limit."""
        k = (call.function_name, call.input_bytes)
        self._counts[k] = self._counts.get(k, 0) + 1
        return self._limit is not None and self._counts[k] >= self._limit


@dataclass(frozen=True)
class Committed:
    outcome: Outcome
    attempt: int


@dataclass(frozen=True)
class Deviation:
    """Validate ended at step_id, V rolled back. memo is that of V's run: the
    calls before step_id with V's results, and as its tail the entries of the
    memo before it from there on."""

    memo: Memo
    step_id: int


class Attempt:
    def __init__(
        self,
        *,
        attempt: int,
        execution: WorkflowExecution,
        spec: WorkflowSpec,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        binding: DatabaseBinding,
        status: WorkflowStatusManager,
        canon: Canonicalizer,
        config: DoryConfig,
        records: RecordedSteps,
        deviation_limit: Optional[int] = None,
    ) -> None:
        self.attempt = attempt
        self.execution = execution
        self.spec = spec
        self.args = args
        self.kwargs = kwargs
        self.binding = binding
        self.status = status
        self.canon = canon
        self.config = config
        self.records = records  # what the host keeps of the completed steps (_records.py)
        self._deviations = Repeats(deviation_limit)  # in V
        self._early_deviations = Repeats(deviation_limit)  # found outside V (_check_early)
        self.phase: Optional[str] = None  # PREPARE, VALIDATE or REPAIR while the function runs
        self.memo = Memo()  # the memo the running function's run writes
        self._old = Memo()  # the memo it reads: the one of the run before
        self._start = 0  # repair: the step it starts from, d
        self._matches = True  # repair: no request from d on has changed so far
        self._db_steps = 0  # db steps called in this run: the next one's number less 1
        self.v: Optional[BusinessTx] = None
        self.v_snapshot: Optional[str] = None  # the latest V's (_progress.py)
        self._backoffs = 0  # conflicts and lock timeouts outside V in this attempt (_backoff_outside_v)
        # Early repair (§4.5): the step the last run ended at because a
        # transaction outside V found it changed. Cleared by each run.
        self.early_deviation: Optional[int] = None
        # The db step the running early repair is for, and the ones whose
        # changed result changed no request in such a run (_check_early).
        self._early_for: Optional[StepKey] = None
        self._unseen: set[StepKey] = set()
        self.next_step_id = 0  # reset for each run of the function (§3.3)
        self._open = False  # step calls are accepted: the function's run has not ended
        self._run_no = 0  # counts runs; a step that outlives its run is not recorded
        self._run_thread: Optional[int] = None  # the thread the function runs on
        self._in_flight: set[asyncio.Future[None]] = set()  # async steps not finished
        self._ending: Union[DoryError, DorySignal, None] = None  # ends the running function's run

    # --- the three phases -----------------------------------------------------

    @contextmanager
    def entered(self) -> Iterator[Attempt]:
        """Make this attempt the current attempt for its duration, and roll
        back V if an error left it open."""
        token = _current.set(self)
        try:
            yield self
        finally:
            _current.reset(token)
            if self.v is not None:
                self.binding.rollback(self.v)

    def prepare(self) -> Memo:
        """① Run the function from the top outside V and write every call
        into a new memo (§4.2, §4.5). After a crash the calls the host has
        a record of take the recorded results (_records.py)."""
        self.event(PREPARE, "run the function")
        if len(self.records):
            self.event(PREPARE, "the host has records of an earlier execution", detail=f"{len(self.records)} steps")
        return self._run_outside(PREPARE, Memo(), 0)

    def validate(self, memo: Memo) -> Union[Committed, Deviation]:
        """② Open V and run the function in it (§4.3): db steps execute in V,
        compute steps take the memo's results. Commit what the function did
        and returned; or, at the first compute step the memo has no result
        for, roll V back and report the deviation."""
        self.event(VALIDATE, "begin V")
        self._unseen.clear()
        v = self.v = self.binding.begin()
        self.v_snapshot = v.snapshot
        self.binding.savepoint(v, VALIDATE_START)  # for business errors (§8.4)
        try:
            outcome = self._run(VALIDATE, memo)
        except RequestChanged as exc:
            d = exc.step_id
            deviation = Deviation(Memo(self.memo.entries[:d], memo.rest(d)), d)
            if exc.changed:
                self._explain(memo, deviation, exc.where)
            return deviation
        if outcome.kind == "error":
            # The function failed on what V read: the workflow really fails (§8.4).
            tx, self.v = self.v, None
            assert tx is not None
            self.binding.rollback(tx)
            raise DoryError(
                Reason.WORKFLOW_ERROR,
                attempt=self.attempt,
                detail=self.canon.decode(outcome.payload),
            )
        return self.commit(outcome)

    def repair(self, memo: Memo, step_id: int) -> Memo:
        """③ Run the function again outside V, on a new memo (§4.4): the
        calls before step_id take the results memo has for them; from there
        on db steps execute, and compute steps whose request memo has no
        result for."""
        self.event(REPAIR, f"run the function from step {step_id}")
        return self._run_outside(REPAIR, memo, step_id)

    # --- calls from the host: run_db_step and run_compute_step in _runtime --

    def run_db_step(
        self,
        name: str,
        invoke: DbStepInvoker,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        database_url: str,
    ) -> Any:
        """A db step the workflow function called. It runs in a savepoint of
        V or of a transaction outside V, never in a transaction of its own.
        database_url is the database its function expects: it must be the
        business database."""
        with self._ends_run():
            if not self.binding.same_database(database_url):
                raise DoryError(
                    Reason.UNSUPPORTED,
                    f"{name}: a db step on another database inside a Dory workflow",
                    attempt=self.attempt,
                )
            return self.call_step(StepKind.DB, name, None, invoke, args, kwargs)

    def run_compute_step(
        self,
        name: str,
        options: Optional[DoryStepOptions],
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        retry: RetryPolicy,
    ) -> Any:
        """A compute step the workflow function called. The host must have
        marked it as one (options, possibly empty; Appendix A.4); its
        contract version is the declared one or a digest of its code
        (§7.1). A step without retries of its own gets the settings'
        compute_retry (§7.3). For an async step function this returns a
        coroutine, which runs the step when it is awaited."""
        with self._ends_run():
            if options is None:
                raise DoryError(
                    Reason.UNSUPPORTED,
                    f"{name}: a step in a Dory workflow must be marked as a compute step",
                    attempt=self.attempt,
                )
            version = step_version(options, fn)
            if not retry.retries_allowed and self.config.compute_retry is not None:
                retry = self.config.compute_retry
            if inspect.iscoroutinefunction(fn):
                return self._call_compute_async(name, version, fn, args, kwargs, retry)
            if inspect.iscoroutinefunction(retry.should_retry):
                raise DoryError(Reason.UNSUPPORTED, f"{name}: a sync step with an async should_retry")
            return self.call_step(StepKind.COMPUTE, name, version, fn, args, kwargs, retry)

    def call_step(
        self,
        kind: StepKind,
        name: str,
        version: Optional[str],
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        retry: Optional[RetryPolicy] = None,
    ) -> Any:
        """Handle one step call of the running function, a db step or a
        sync compute step. Returns a decoded copy of the canonical result,
        or raises StepError or ComputeStepError for an error result (§3.4)."""
        call = self._arrive(kind, name, version, fn, args, kwargs, retry)
        return self._hand(call, self._handle(call))

    async def _call_compute_async(
        self,
        name: str,
        version: str,
        fn: Callable[..., Awaitable[Any]],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        retry: RetryPolicy,
    ) -> Any:
        """An async compute step. It gets its step ID now, when it starts;
        other steps may run while it waits for its result (§3.3)."""
        with self._ends_run():
            call = self._arrive(StepKind.COMPUTE, name, version, fn, args, kwargs, retry)
            step_id, run_no = call.key.step_id, self._run_no
            taken = self._from_memo(call)
            if taken is None:
                self.memo.reserve(call)
                self.event(self.phase, "execute", call)
            finished: asyncio.Future[None] = asyncio.get_running_loop().create_future()
            self._in_flight.add(finished)
            token = _executing.set(call)
            try:
                if taken is not None:
                    await self._in_turn(taken)
                    return self._hand(call, taken.result)
                result, cancelled = await self._execute_compute_step_async(call)
            finally:
                _executing.reset(token)
                self._in_flight.discard(finished)
                finished.set_result(None)
            if run_no != self._run_no:
                raise DoryError(Reason.UNSUPPORTED, f"{call.key} outlived its run of the workflow function")
            self.event(self.phase, "result", call, _show(result))
            overtaken = self.next_step_id - step_id - 1
            self.memo.fill(step_id, result, overtaken, cancelled is not None)
            self.records.keep(self.memo[step_id])
            if cancelled is not None:
                raise cancelled  # asyncio's cancellation goes on as such
            return self._hand(call, result)

    async def _in_turn(self, entry: MemoEntry) -> None:
        """Before an async step's recorded result is handed out: let as many
        steps start as had started when the step returned in the run it is
        taken from, so that what the function calls next is numbered as it
        was then. In V a step that the function cancelled in that run
        (asyncio.wait_for, a failing member of its group) does not return but
        waits for the cancel. Neither has to come: the function may go
        another way now. When no step has started for SETTLE_SECONDS the
        result is handed out, and a step that is not cancelled again is a
        deviation, since the memo has no result of it."""
        step_id = entry.call.key.step_id
        started, since = self.next_step_id, time.monotonic()
        while entry.cancelled or self.next_step_id - step_id - 1 < entry.overtaken:
            idle = time.monotonic() - since
            if idle > SETTLE_SECONDS:
                if entry.cancelled:
                    self._deviate(step_id, changed=False)
                return
            await asyncio.sleep(0 if idle < SETTLE_SECONDS / 10 else SETTLE_SECONDS / 100)
            if self._ending is not None:
                raise self._ending
            if self.next_step_id != started:
                started, since = self.next_step_id, time.monotonic()

    def _arrive(
        self,
        kind: StepKind,
        name: str,
        version: Optional[str],
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        retry: Optional[RetryPolicy],
    ) -> StepCall:
        """A step call reaches the running function's run: check that it may
        run here, and give it the next step key."""
        executing = _executing.get()
        if executing is not None:
            raise DoryError(
                Reason.UNSUPPORTED,
                f"{name} called inside step {executing.function_name}",
                attempt=self.attempt,
            )
        if self.phase is None or not self._open:
            raise DoryError(Reason.UNSUPPORTED, f"{name} called outside the workflow function")
        if threading.get_ident() != self._run_thread:
            raise DoryError(
                Reason.UNSUPPORTED,
                f"{name} called from another thread than the workflow function's",
                attempt=self.attempt,
            )
        return self._new_call(kind, name, version, fn, args, kwargs, retry)

    def _hand(self, call: StepCall, result: StepResult) -> Any:
        if result.error is not None:
            if call.kind is StepKind.COMPUTE:
                raise ComputeStepError(result.error, str(call.key))
            raise StepError(result.error, str(call.key))
        assert result.output is not None
        return self.canon.decode(result.output)

    def refuse(self, operation: str) -> None:
        """The workflow function started an operation of the host other than
        a step call: it would have effects outside V (Appendix A.4)."""
        self.fail_run(f"{operation} inside a Dory workflow")

    def fail_run(self, message: str) -> NoReturn:
        """Raise DoryError UNSUPPORTED, which fails the function's run even
        when the function catches it (§3.1)."""
        with self._ends_run():
            raise DoryError(Reason.UNSUPPORTED, message, attempt=self.attempt)
        raise AssertionError("unreachable")

    def leave_v(self, why: str) -> None:
        """The host has to do something now that must not happen while V is
        open. In V: a deviation at the next step, so V is rolled back and
        repair comes here again without it. Anywhere else nothing."""
        if self.phase != VALIDATE:
            return
        with self._ends_run():
            self.event(VALIDATE, "cannot go on in V", detail=why)
            self._deviate(self.next_step_id, changed=False)

    @contextmanager
    def _ends_run(self) -> Iterator[None]:
        """Around a step call or a refused operation: a DoryError or a signal
        ends the function's run even when the function catches it (§3.1).
        Once one has, every later step call of the run raises it again."""
        if self._ending is not None and self._open:
            raise self._ending
        run_no = self._run_no
        try:
            yield
        except (DoryError, DorySignal) as exc:
            if self._ending is None and self._open and run_no == self._run_no:
                self._ending = exc
            raise

    # --- running the function -------------------------------------------------

    def _run_outside(self, phase: str, old: Memo, start: int) -> Memo:
        """Prepare and repair: run the function outside V on a new memo. The
        run may end early (§4.5); its memo then ends there, and what old had
        from there on stays as its tail."""
        early, self.early_deviation = self.early_deviation, None
        self._early_for = None if early is None else old[early].call.key
        try:
            self._run(phase, old, start)
            self.memo.complete = True
        except EarlyEnd as exc:
            self.event(phase, "early end", detail=str(exc))
        except EarlyDeviation as exc:
            self.early_deviation = exc.step_id
            self.event(phase, f"early repair: deviation at step {exc.step_id}")
        self.memo.tail = old.rest(len(self.memo))
        self.event(phase, "memo complete" if self.memo.complete else "memo incomplete")
        return self.memo

    def _run(self, phase: str, old: Memo, start: int = 0) -> Outcome:
        """Run the workflow function once from the top, on a new memo and on
        fresh copies of its arguments, and return its outcome: what it
        returned or raised. A DoryError or a signal raised into it ends the
        run instead, whatever the function made of it."""
        self.phase, self.memo, self._old, self._start = phase, Memo(), old, start
        self.next_step_id = self._db_steps = 0
        self._matches = True
        self._run_no += 1
        self._ending = None
        self._open = True
        args, kwargs = copy.deepcopy((self.args, self.kwargs))
        output: Any = None
        error: Optional[BaseException] = None
        try:
            if inspect.iscoroutinefunction(self.spec.function):
                output, error = self._call_async_function(phase, args, kwargs)
            else:
                self._run_thread = threading.get_ident()
                output = self.spec.function(*args, **kwargs)
        except Exception as exc:
            error = exc
        except BaseException:
            if self._ending is None:
                raise
        finally:
            self._open = False
            self.phase = None
        if self._ending is not None:
            raise self._ending
        if isinstance(error, DoryError):
            raise error
        if error is not None:
            return self._error_outcome(error)
        return Outcome("output", self.canon.result_bytes(output))

    def _call_async_function(
        self, phase: str, args: tuple[Any, ...], kwargs: dict[str, Any]
    ) -> tuple[Any, Optional[BaseException]]:
        """Run an async workflow function and wait for it here: outside V on
        its event loop, in V on one of its own in this thread. The task it
        runs in copies this thread's context, in which this attempt is the
        current one."""
        loop = self.spec.loop
        coro = self._run_on_loop(args, kwargs)
        if loop is None or phase == VALIDATE:
            return asyncio.run(coro)
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        while True:
            try:
                return future.result(timeout=1.0)
            except TimeoutError:
                if loop.is_closed():  # the run can no longer end
                    raise RuntimeError("the event loop of the workflow function closed") from None

    async def _run_on_loop(
        self, args: tuple[Any, ...], kwargs: dict[str, Any]
    ) -> tuple[Any, Optional[BaseException]]:
        """What the function returned, or the exception it ended with."""
        self._run_thread = threading.get_ident()
        try:
            try:
                return await self.spec.function(*args, **kwargs), None
            finally:
                # The run ends when every step it started has finished, as
                # those asyncio.gather left running after an exception.
                while self._in_flight:
                    await asyncio.wait(list(self._in_flight))
                self._open = False
        except (Exception, asyncio.CancelledError) as exc:
            return None, exc

    def _from_memo(self, call: StepCall) -> Optional[MemoEntry]:
        """The result the call takes from the memo of the run before, written
        into this run's; None when the call must execute. In V a compute step
        never executes: without a result it is a deviation, which ends the
        run. With repair_mode "prefix" repair takes results only up to the
        first request that changed; that is the deviation, but for early
        repair, which starts at a db step.

        What the host has recorded of an earlier execution that crashed
        (_records.py) is prepare's memo of the run before. Repair looks there
        for a compute step the memo has nothing for, since prepare may have
        ended early."""
        i, old = call.key.step_id, self._old
        own = old.own(i)
        found = own
        if own is None and self.config.repair_mode == "reuse":
            found = old.past_end(i)
            if found is not None and found.result.is_error:
                found = None  # a run that had reached it would have tried again
            if found is None and self.phase == REPAIR and call.kind is StepKind.COMPUTE:
                found = self.records.find(call)
        same = found is not None and found.records(call)

        if self.phase == VALIDATE:
            if call.kind is StepKind.DB:
                return None
            if not same:
                # Another call than before, or one after the function had
                # returned; not when that run just had not come this far.
                other = own is not None and own.call != call
                if own is not None and other:
                    self.event(VALIDATE, "request changed", call, _difference(own.call, call))
                self._deviate(i, changed=other or (own is None and old.complete), where=str(call.key))
            self.event(VALIDATE, "take recorded output", call)
        elif self.phase == REPAIR and i < self._start and own is not None and same:
            if own.cancelled:
                return None  # there is no result: ask again
            self.event(REPAIR, "claim", call)
        elif self.phase == REPAIR:
            if i < self._start:
                # The function went another way than in V, on the same data.
                self.event(REPAIR, "not the memo's call: go on from here", call)
                self._start = i
            if call.kind is StepKind.DB:
                return None
            if (
                not same
                or (found is not None and found.result.is_error)
                or (self.config.repair_mode == "prefix" and not self._matches)
            ):
                self._matches = False
                return None
            self.event(REPAIR, "reuse", call, "input unchanged")
        else:
            found = self.records.find(call)
            if found is None:
                return None
            self.event(PREPARE, "take recorded result", call, _show(found.result))
        assert found is not None
        # The call is this run's: executing it again later uses this run's function.
        entry = self.memo.add(dataclasses.replace(found, call=call))
        if self.phase != VALIDATE:
            self.records.keep(entry)  # what V gave a call before the deviation, for one
        return entry

    def _handle(self, call: StepCall) -> StepResult:
        """Take the call's result from the memo, or execute it and write it
        into this run's memo."""
        taken = self._from_memo(call)
        if taken is not None:
            if taken.cancelled:
                self._deviate(call.key.step_id, changed=False)  # it was an async step then
            return taken.result
        snapshot = None
        if call.kind is StepKind.COMPUTE:
            result = self._execute_compute_step(call)
            self.event(self.phase, "result", call, _show(result))
        elif self.phase == VALIDATE:
            result, snapshot = self._run_in_v(call), self.v_snapshot
        else:
            result, snapshot = self._run_outside_v(call)
            self.event(self.phase, "run outside V", call, _show(result))
        entry = self.memo.add(MemoEntry(call, result, snapshot))
        if self.phase != VALIDATE:
            self.records.keep(entry)
        return result

    # --- in V -----------------------------------------------------------------

    def _run_in_v(self, call: StepCall) -> StepResult:
        """Run a db step in V. A result that differs from the memo's is no
        deviation by itself: what counts is whether a compute step's request
        changes with it."""
        assert self.v is not None
        try:
            result = self.execute_db_step(self.v, call)
        except RetryableDbError as exc:
            tx, self.v = self.v, None
            self.binding.rollback(tx)  # validate begins a new V next time
            raise ValidationConflict(exc.sqlstate) from exc
        self.event(VALIDATE, "run in V", call)
        was = self._old.own(call.key.step_id)
        if was is not None and was.call == call and not result.same_as(was.result):
            self.event(
                VALIDATE, "changed", call, f"recorded {_show(was.result)}, now {_show(result)}"
            )
        return result

    def _deviate(self, step_id: int, *, changed: bool, where: str = "") -> NoReturn:
        """End V's run at step_id. V is rolled back first, confirmed, before
        repair may execute a compute step (§4.4)."""
        assert self.v is not None
        self.event(VALIDATE, f"deviation at step {step_id}: roll back V")
        tx, self.v = self.v, None
        self.binding.rollback_confirmed(tx)
        raise RequestChanged(step_id, changed=changed, where=where)

    def _explain(self, old: Memo, deviation: Deviation, where: str) -> None:
        """The function made another call at the deviation, where, than in the
        run old is of: go on only if data that others changed can be why
        (§8.6, _progress.py).

        When every call before it was the same and gave the same result, the
        function itself is not deterministic. Otherwise it depends on whether
        anyone has committed since that run first read: if not, a db step
        that gave another result with the same input is not deterministic,
        or, without one, the function. Where Dory cannot tell, and with
        max_step_deviations set, repeated deviations are counted instead, by
        the db step whose result changed."""
        d = deviation.step_id
        before = list(zip(old.entries[:d], deviation.memo.entries))
        if all(a.call == b.call and a.result.same_as(b.result) for a, b in before):
            raise DoryError(
                Reason.NONDETERMINISTIC_WORKFLOW,
                f"the workflow function made another call at {where} although every step "
                "before it gave the same result: its requests hold something that changes from "
                "run to run, such as the time, a random value, or what a compute step left "
                "somewhere else than in its result",
                attempt=self.attempt,
                step_key=where,
            )
        read_on = [a.snapshot for a, _ in before if a.call.kind is StepKind.DB]
        progressed = self.binding.committed_since(read_on[0]) if read_on else False
        step = next(
            (b.call for a, b in before if a.call == b.call and not a.result.same_as(b.result)), None
        )
        if progressed is False and step is None:
            raise DoryError(
                Reason.NONDETERMINISTIC_WORKFLOW,
                f"the workflow function made another call at {where} although nothing it had "
                "read was changed",
                attempt=self.attempt,
                step_key=where,
            )
        if progressed is False and step is not None:
            raise DoryError(
                Reason.NONDETERMINISTIC_STEP,
                f"{step.function_name} gave another result with the same input, which changed "
                f"the request at {where}, though nothing was committed on the database since "
                "it read",
                attempt=self.attempt,
                step_key=str(step.key),
            )
        if progressed:
            self.event(VALIDATE, "others committed since the run before read")
        if step is not None and self._deviations.reached(step):
            raise DoryError(
                Reason.NONDETERMINISTIC_STEP,
                f"{step.function_name} kept giving other results with the same input, which "
                f"changed the request at {where}",
                attempt=self.attempt,
                step_key=str(step.key),
            )

    # --- outside V (prepare and repair) ---------------------------------------

    def _run_outside_v(self, call: StepCall) -> tuple[StepResult, Optional[str]]:
        """Run a db step of prepare or repair outside V, after this run's
        earlier db steps (§4.5); returns its result and the snapshot it read
        on. With replay_writers_only the earlier steps that are known to have
        left nothing in their transaction are not executed again; a step of
        which that is not known, as after V gave its result, is executed
        and measured. Early validation compares the reads' results, so with
        it none is left out. A conflict or timing error is tried again once; a second one ends
        the run early. After a conflict or a lock wait that was given up the
        attempt waits before either (_backoff_outside_v). With
        early_validation on, the re-executed earlier steps are compared with
        the memo (_check_early)."""
        mode = self.config.early_validation
        entries = self.memo.db_entries()
        measure: set[int] = set()
        if self.config.replay_writers_only and mode == "off":
            entries = [e for e in entries if e.result.left is not False]
            measure = {e.call.key.step_id for e in entries if e.result.left is None}
            measure.add(call.key.step_id)
        prior = [e.call for e in entries]
        tries = 0
        while True:
            misses: list[tuple[MemoEntry, StepResult]] = []

            def stop(i: int, now: StepResult) -> bool:
                if now.same_as(entries[i].result) or entries[i].call.key in self._unseen:
                    return False
                misses.append((entries[i], now))
                return mode == "repair"  # observe: compare them all, run the call

            try:
                done = self.binding.run_outside_v(
                    prior, call, self._runner, None if mode == "off" else stop, measure
                )
            except RetryableDbError as exc:
                tries += 1
                if exc.sqlstate in (CONFLICT, LOCK_TIMEOUT):
                    self._backoff_outside_v(call, exc.sqlstate)
                if tries == 2:
                    raise EarlyEnd(f"{call.key} failed outside V with {exc.sqlstate}") from exc
                self.event(self.phase, f"{exc.sqlstate} outside V, try again", call)
                continue
            for step, now in zip(prior, done.earlier):
                if step.key.step_id in measure:
                    self.memo.learn(step.key.step_id, now.left)
            if mode != "off" and prior:
                self._check_early(call, len(done.earlier) - len(misses), misses)
            if done.result is None:
                mode = "observe"  # the miss is V's to judge: run the call all the same
                continue
            return done.result, done.snapshot

    def _check_early(
        self, call: StepCall, matched: int, misses: list[tuple[MemoEntry, StepResult]]
    ) -> None:
        """Early validation (§4.5): the transaction outside V for call
        re-executed the run's earlier db steps; log what it found. In
        observe mode that is all. In repair mode the run ends here
        (EarlyDeviation) at the first miss that others' commits can explain,
        and repair starts from that step without V. One they cannot explain,
        or that keeps coming where Dory cannot tell, is a step that gives
        another result each time: the run goes on, and V finds out whether a
        request changes with it. So it does when this run is the repair for
        the same step and every request in it so far was the recorded one:
        the model does not see what changed (a new ID, a count the code keeps
        to itself), and starting again would only find it changed again. The
        step is then not compared any more until V has had its turn."""
        self.event(self.phase, "early check", call, f"{matched} steps match")
        for entry, now in misses:
            self.event(
                self.phase, "early miss", entry.call,
                f"recorded {_show(entry.result)}, now {_show(now)}",
            )
        if not misses or self.config.early_validation != "repair":
            return
        missed = misses[0][0]
        if missed.call.key == self._early_for and self._matches:
            self.event(self.phase, "changed no request: go on", missed.call)
            self._unseen.add(missed.call.key)
            return
        progressed = self.binding.committed_since(missed.snapshot)
        if progressed is False or self._early_deviations.reached(missed.call):
            return
        if progressed:
            self.event(self.phase, "others committed since it read", missed.call)
        raise EarlyDeviation(missed.call.key.step_id)

    def _backoff_outside_v(self, call: StepCall, sqlstate: str) -> None:
        """Wait after a transaction outside V met a conflict (40001) or gave
        up a lock wait (55P03), before its step is tried again or the run
        ends early and validate takes its turn. What it ran into is usually
        still there: the lock is still held, or the other transaction is
        still writing the row. Trying again at once then fails again, and
        when many workflows want one row, their retries keep the one that
        has it from finishing, which keeps them retrying. The wait is
        outside_v_lock_backoff_seconds after the attempt's first such error
        and doubles with each further one, up to
        outside_v_lock_backoff_max_seconds. The count is the attempt's and
        does not start again when a transaction outside V runs through:
        that the step ran does not mean the workflow can commit, the
        validate after it may well fail, and a workflow that keeps failing
        should come back later each time. The wait is taken at random from
        the second half of that time, so that the workflows do not come
        back together. A deadlock victim (40P01) is tried again at once:
        the database has ended the deadlock already."""
        base = self.config.outside_v_lock_backoff_seconds
        if base <= 0:
            return
        self._backoffs += 1
        delay = growing_wait(base, self.config.outside_v_lock_backoff_max_seconds, self._backoffs)
        self.event(self.phase, f"{sqlstate} outside V, wait {delay * 1000:.0f} ms", call)
        time.sleep(delay)

    def _execute_compute_step(self, call: StepCall) -> StepResult:
        """Execute the compute step with its retry policy, taking one unit of
        budget for every try (§7.3, §8.6). No database transaction is open:
        V is closed, and a transaction outside V ends before its call returns
        (§1.2). A DoryError, from the budget, from a refused call inside the
        step or from encoding the result (SIZE_LIMIT), is not the step's
        result: it fails the run."""
        self.event(self.phase, "execute", call)
        inv = call.invocation

        tries = 0

        def execute() -> Any:
            nonlocal tries
            self.status.reserve(self.execution, BudgetKind.STEP_EXECUTION)
            tries += 1
            token = _executing.set(call)
            try:
                return inv.fn(*inv.args, **inv.kwargs)
            except Exception as exc:
                self._failed_try(call, tries, exc)
                raise
            finally:
                _executing.reset(token)

        try:
            value = call_with_retry(execute, inv.retry)
        except DoryError:
            raise
        except Exception as exc:
            return StepResult(error=_step_error(exc))
        return StepResult(output=self.canon.result_bytes(value))

    async def _execute_compute_step_async(
        self, call: StepCall
    ) -> tuple[StepResult, Optional[asyncio.CancelledError]]:
        """_execute_compute_step for an async step. A step that is
        cancelled, as by asyncio.wait_for or a failing TaskGroup, ends with an
        error result, like a step that raised, and the cancellation is
        returned to go on."""
        inv = call.invocation

        tries = 0

        async def execute() -> Any:
            nonlocal tries
            self.status.reserve(self.execution, BudgetKind.STEP_EXECUTION)
            tries += 1
            try:
                return await inv.fn(*inv.args, **inv.kwargs)
            except Exception as exc:
                self._failed_try(call, tries, exc)
                raise

        try:
            value = await call_with_retry_async(execute, inv.retry)
        except DoryError:
            raise
        except asyncio.CancelledError as exc:
            return StepResult(error=_step_error(exc)), exc
        except Exception as exc:
            return StepResult(error=_step_error(exc)), None
        return StepResult(output=self.canon.result_bytes(value)), None

    # --- shared ---------------------------------------------------------------

    def execute_db_step(self, tx: BusinessTx, call: StepCall) -> StepResult:
        """Run one db step in a savepoint of tx (V)."""
        return self.binding.run_in_savepoint(tx, call, self._runner(call))

    def _runner(self, call: StepCall) -> StepRunner:
        """Runs the db step's function through the host's invoker, on fresh
        copies of its arguments, with the controlled session."""
        inv = call.invocation

        def runner(session: Any) -> Any:
            token = _executing.set(call)
            try:
                return inv.fn(session, copy.deepcopy(inv.args), copy.deepcopy(inv.kwargs))
            finally:
                _executing.reset(token)

        return runner

    def commit(self, outcome: Outcome) -> Committed:
        """Commit V with the workflow's outcome (§8.3). A business error first
        undoes the workflow's writes and is committed as ERROR (§8.4).

        When the acknowledgement of COMMIT is lost, RESOLVING (§8.5) finds out
        what happened before anything else runs. It first ends V's session on
        the server, if that still runs: V has committed if it ran COMMIT, and
        is rolled back otherwise. Then it reads the workflow's row: the
        recorded outcome if V committed, or a ValidationConflict, so that
        validate runs again on the same memo, if it did not.

        An output goes through the workflow's export hook first (_export):
        what commits is what the hook made of it with V's environment."""
        assert self.v is not None
        tx, self.v = self.v, None
        if outcome.kind == "output" and self.spec.export is not None:
            outcome = self._export(tx, outcome)
        self.event(VALIDATE, "commit")
        try:
            if outcome.kind == "business_error":
                self.binding.rollback_to_savepoint(tx, VALIDATE_START)
                self.binding.commit(
                    tx, self.execution, WorkflowStatus.ERROR, outcome, Reason.BUSINESS_ERROR
                )
            else:
                self.binding.commit(tx, self.execution, WorkflowStatus.SUCCESS, outcome)
        except CommitOutcomeUnknown:
            self.event(VALIDATE, "commit acknowledgement lost: resolving")
            ended = self.binding.end_session(tx)
            self.event(VALIDATE, "V's session is gone" if ended else "could not end V's session")
            recorded = self.status.resolve_commit(self.execution)
            if recorded is None:
                self.event(VALIDATE, "resolved: V did not commit")
                raise ValidationConflict("08006") from None
            self.event(VALIDATE, "resolved: V committed")
            return Committed(recorded, self.attempt)
        return Committed(outcome, self.attempt)

    def _export(self, tx: BusinessTx, outcome: Outcome) -> Outcome:
        """Inside V, the function having run there: the export hook gets the
        output it returned and V's environment, the handles V's db steps
        bound, and returns the output to commit. A validate that runs again
        exports again, with its own V. A hook that raises rolls V back and
        fails the workflow with WORKFLOW_ERROR, as an error of the workflow
        function in V does (§8.4): nothing commits. What makes a hook fail
        is mostly in the output itself, such as a reference to a handle no
        step bound, which another V would not change."""
        assert self.spec.export is not None
        try:
            output = self.spec.export(self.canon.decode(outcome.payload), MappingProxyType(tx.env))
            exported = Outcome("output", self.canon.result_bytes(output))
        except DoryError:
            self.binding.rollback(tx)  # an output too large (SIZE_LIMIT), say
            raise
        except Exception as exc:
            self.binding.rollback(tx)
            self.event(VALIDATE, "export failed", detail=f"{type(exc).__name__}: {exc}")
            raise DoryError(
                Reason.WORKFLOW_ERROR,
                f"export failed: {type(exc).__name__}: {exc}",
                attempt=self.attempt,
            ) from exc
        self.event(VALIDATE, "exported")
        return exported

    def event(
        self,
        phase: Optional[str],
        action: str,
        call: Optional[StepCall] = None,
        detail: str = "",
    ) -> None:
        """What the attempt did, at DEBUG: "Dory refund-0001 a1 VALIDATE run in V 3:read_refund_total"."""
        key = f" {call.key}" if call is not None else ""
        more = f": {detail}" if detail else ""
        logger.debug(
            f"Dory {self.execution.workflow_id} a{self.attempt} {phase} {action}{key}{more}"
        )

    def _failed_try(self, call: StepCall, tries: int, exc: Exception) -> None:
        error = _step_error(exc)
        self.event(self.phase, f"try {tries} failed", call, f"{error.category}: {error.message}")

    def _new_call(
        self,
        kind: StepKind,
        name: str,
        version: Optional[str],
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        retry: Optional[RetryPolicy],
    ) -> StepCall:
        input_bytes = self.canon.input_bytes(args, kwargs)
        key = StepKey(self.next_step_id, name)
        self.next_step_id += 1
        if kind is StepKind.DB:
            # db steps are executed again later; keep a private copy of the arguments.
            inv = Invocation(fn, copy.deepcopy(args), copy.deepcopy(kwargs))
            self._db_steps += 1
            return StepCall(key, kind, name, version, input_bytes, inv, self._db_steps)
        inv = Invocation(fn, args, kwargs, retry)
        return StepCall(key, kind, name, version, input_bytes, inv)

    def _error_outcome(self, exc: BaseException) -> Outcome:
        """A db step's error result re-raised by the function, or a declared
        business exception, is a business error (§8.4); any other exception
        is the workflow's error."""
        data: dict[str, Any]
        if isinstance(exc, StepError):
            kind = "business_error"
            data = {
                "kind": "step_error",
                "step_key": exc.step_key,
                "error": dataclasses.asdict(exc.error),
            }
        elif self.spec.business_errors and isinstance(exc, self.spec.business_errors):
            kind = "business_error"
            data = {
                "kind": "declared",
                "type": f"{type(exc).__module__}.{type(exc).__qualname__}",
                "args": list(exc.args),
            }
        else:
            kind = "error"
            data = {"type": type(exc).__qualname__, "message": str(exc)}
        return Outcome(kind, self.canon.result_bytes(data))  # type: ignore[arg-type]


def call_with_retry(fn: Callable[[], R], retry: Optional[RetryPolicy]) -> R:
    """Call fn, retrying exceptions as the retry policy says. A DoryError is
    not retried."""
    if retry is None or not retry.retries_allowed:
        return fn()
    delay = retry.interval_seconds
    attempts = max(retry.max_attempts, 1)
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except DoryError:
            raise
        except Exception as exc:
            if attempt == attempts or (
                retry.should_retry is not None and not retry.should_retry(exc)
            ):
                raise
            time.sleep(delay)
            delay *= retry.backoff_rate
    raise AssertionError("unreachable")


async def call_with_retry_async(
    fn: Callable[[], Coroutine[Any, Any, R]], retry: Optional[RetryPolicy]
) -> R:
    """Await fn(), retrying exceptions as the retry policy says; its
    should_retry may be async. A DoryError is not retried."""
    if retry is None or not retry.retries_allowed:
        return await fn()
    delay = retry.interval_seconds
    attempts = max(retry.max_attempts, 1)
    for attempt in range(1, attempts + 1):
        try:
            return await fn()
        except DoryError:
            raise
        except Exception as exc:
            if attempt == attempts:
                raise
            if retry.should_retry is not None:
                again = retry.should_retry(exc)
                if inspect.isawaitable(again):
                    again = await again
                if not again:
                    raise
            await asyncio.sleep(delay)
            delay *= retry.backoff_rate
    raise AssertionError("unreachable")


def _show(result: StepResult, limit: int = 120) -> str:
    """A short text of a result for the DEBUG log."""
    if result.output is not None:
        text = result.output.decode("utf-8", "replace")
    else:
        text = f"error {result.error}"
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _difference(was: StepCall, now: StepCall, limit: int = 60) -> str:
    """Where two calls at one position differ, for the DEBUG log."""
    if (was.key, was.version) != (now.key, now.version):
        return f"recorded {was.key}"
    a, b = was.input_bytes, now.input_bytes
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    start = max(i - 20, 0)
    old, new = (x[start : start + limit].decode("utf-8", "replace") for x in (a, b))
    return f"recorded ...{old}..., now ...{new}..."


def _step_error(exc: BaseException) -> CanonicalError:
    text = str(exc).strip()
    return CanonicalError(
        category=type(exc).__name__,
        sqlstate=None,
        constraint=None,
        object_name=None,
        message=text.splitlines()[0] if text else type(exc).__name__,
    )
