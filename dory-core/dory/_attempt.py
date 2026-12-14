"""One attempt of a Dory workflow (design §4.1): prepare, then validate and
repair in turn until validate commits.

    memo = attempt.prepare()                        # run the function outside V
    result = attempt.validate(memo)                 # short SERIALIZABLE transaction V
    while not committed:
        attempt.repair(memo, result.deviations)     # outside V, run again what is affected
        result = attempt.validate(memo)

The workflow function calls two kinds of step, and Dory handles each call:

    db step       SQL on the business database. In prepare and repair it runs
                  outside V, in a transaction that is rolled back; in
                  validate in a savepoint of V; never in a database
                  transaction of its own that commits.
    compute step  no database access, usually one model call. It executes
                  with no database transaction open.

prepare runs the function from the top and writes every call into a new,
empty memo. Each db step runs outside V: in a new SERIALIZABLE database
transaction that first re-executes this run's earlier db steps that changed
rows or bound handles, so it sees the run's own writes and handles, and is
then rolled back (§4.5); an earlier db step that left nothing is not
re-executed. Every business transaction Dory opens is SERIALIZABLE; V
differs only in that it commits. Compute steps execute.

Each step call has parents: the earlier steps whose results or database
writes it reads (§3.1). A step call returns its result as a plain value,
and the run records which step each result object came from (Origins,
_origins.py); the steps the objects in a call's arguments came from are its
parents, as an RDD's parent is the RDD it was made from. A value the
function computes from results is a new object, with no steps. A host may
add parents (LangGraph: the steps that wrote the state a node reads). A db
step also has as a parent the run's latest earlier db step that changed rows
or bound handles (its effect, measured when it runs outside V), since it may
read those; that step has the one before it as a parent in turn, so a db
step descends from every earlier db step with an effect. A db step that
left nothing is a parent only of the steps its results reach. A step is
affected when it deviated, or when one of its parents is affected.

validate opens V and checks the memo entry by entry: a db step hits when V
re-executes it with the recorded input and gets the recorded result; a
compute step is taken as recorded. An entry that misses is a deviation: its
descendants are skipped (a db step with an effect is a parent of every later
db step, one that left nothing only of the steps its results reach), and
validate goes on with the other entries. When every entry hits and the function ran to the end, it commits
V with the workflow's outcome. Otherwise it rolls V back and reports the
deviations.

repair runs the function again outside V, on a new memo, comparing each
call with the old entry at its position. Before the first deviation every
call claims its old entry, which must be the same call. After it, a call
that is not affected claims its old entry too: it gets the recorded result
without executing. An affected db step executes outside V; an affected
compute step reuses its old output when its input is unchanged, and
executes otherwise. A call whose input changed, or that has no old entry at
its position (the function took another branch), counts as affected. Then
validate checks the memo again.

While an attempt runs it is the current attempt (current_attempt()). The
host sends each step call the workflow function makes to it, through
run_db_step and run_compute_step in _runtime. A DoryError raised into the
function, by a step call or a refused operation, fails the function's run
even when the function catches it: every later step call of the run raises
it again, and the run ends with it (§3.1).

An async workflow function runs on its event loop (WorkflowSpec.loop),
while the attempt waits for it in its own thread. Its async compute steps
may run concurrently, as a parallel group (§3.3): a step call gets its step
ID when it starts, and asyncio starts the tasks of asyncio.gather or a
TaskGroup in the order they were created, so the members are numbered the
same way in every run. Its entry is reserved then and filled when the step
returns. db steps are sync functions: each runs to its end before the next
call starts, so they run one at a time, in the order of their step IDs,
and each sees the writes of the ones before it. A run ends when the
function has returned and every step it started has finished. Step calls
from another thread are refused.
"""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import inspect
import logging
import random
import threading
import time
from collections.abc import Awaitable, Coroutine, Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Callable, NoReturn, Optional, TypeVar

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
    Nondeterminism,
    Reason,
    RetryableDbError,
    StepError,
    ValidationConflict,
)
from ._memo import PENDING, Memo, MemoEntry, depends_on
from ._origins import Origins, plain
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

# The attempt running in this context, set by Attempt.entered().
_current: ContextVar[Optional[Attempt]] = ContextVar("dory_attempt", default=None)

# The step whose function runs in this context (thread or asyncio task):
# a step call from inside it is refused, and stable_id derives from its key.
_executing: ContextVar[Optional[StepCall]] = ContextVar("dory_executing", default=None)


def current_attempt() -> Optional[Attempt]:
    return _current.get()


def executing_step() -> Optional[StepCall]:
    return _executing.get()


class DeviationTracker:
    """Tells a step that is not deterministic from contention (§8.6,
    _progress.py). A db step whose result changed though nothing was
    committed on the database since it read fails the workflow with
    NONDETERMINISTIC_STEP. One whose data others changed is contention, and
    the workflow goes on. With a limit (max_step_deviations, or where Dory
    cannot tell, SQLite), deviations are also counted per (function name,
    canonical input) over all attempts, and past the limit the workflow fails
    with NONDETERMINISTIC_STEP whatever the reason."""

    def __init__(self, limit: Optional[int]) -> None:
        self._limit = limit
        self._counts: dict[tuple[str, bytes], int] = {}

    def record(self, call: StepCall, progressed: Optional[bool]) -> None:
        """A deviation of call; progressed: whether anyone committed since it
        read (None: cannot tell)."""
        if progressed is False:
            raise DoryError(
                Reason.NONDETERMINISTIC_STEP,
                f"{call.function_name} gave another result with the same input though "
                "nothing was committed on the database since it read",
                step_key=str(call.key),
            )
        k = (call.function_name, call.input_bytes)
        self._counts[k] = self._counts.get(k, 0) + 1
        if self._limit is not None and self._counts[k] >= self._limit:
            raise DoryError(
                Reason.NONDETERMINISTIC_STEP,
                f"{call.function_name} gave another result {self._counts[k]} times "
                "with the same input",
                step_key=str(call.key),
            )


@dataclass(frozen=True)
class Committed:
    outcome: Outcome
    attempt: int


@dataclass(frozen=True)
class Validation:
    """What validate found: the commit, or the step_ids of the entries that
    missed, in order (with len(memo) when the memo is incomplete)."""

    committed: Optional[Committed] = None
    deviations: tuple[int, ...] = ()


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
        deviations: DeviationTracker,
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
        self.deviations = deviations
        self.memo = Memo()  # the memo the function is running on
        self.phase: Optional[str] = None  # PREPARE or REPAIR while the function runs
        # Repair: the memo of the run before, its deviations and the first of
        # them, and the step_ids of this run's affected steps.
        self._old: tuple[MemoEntry, ...] = ()
        self._deviations: frozenset[int] = frozenset()
        self._first = 0
        self._affected: set[int] = set()
        # The latest db step of this run that changed rows or bound handles.
        self._last_effect: Optional[StepKey] = None
        self._db_steps = 0  # db steps called in this run: the next one's number less 1
        self._origins = Origins()  # where the values of the running function's run came from
        self.v: Optional[BusinessTx] = None
        # The snapshots each db step last read on outside V, by step_id, and
        # the one of the latest V (_progress.py).
        self._read_on: dict[int, Optional[str]] = {}
        self.v_snapshot: Optional[str] = None
        self._backoffs = 0  # conflicts and lock timeouts outside V in this attempt (_backoff_outside_v)
        # Early repair (§4.5): the step the last run ended at because a
        # transaction outside V found it changed, and whether others had
        # committed since it read (None: cannot tell). Cleared by each run.
        self.early_deviation: Optional[int] = None
        self.early_progressed: Optional[bool] = None
        self.next_step_id = 0  # reset for each run of the function (§3.3)
        self._open = False  # step calls are accepted: the function's run has not ended
        self._run_no = 0  # counts runs; a step that outlives its run is not recorded
        self._run_thread: Optional[int] = None  # the thread the function runs on
        self._in_flight: set[asyncio.Future[None]] = set()  # async steps not finished
        self._failure: Optional[DoryError] = None  # fails the running function's run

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
        into a new, empty memo (§4.2, §4.5)."""
        memo = Memo()
        self._run_function(PREPARE, memo)
        return memo

    def validate(self, memo: Memo) -> Validation:
        """② Open V and check the memo entry by entry (§4.3): a db step hits
        when V re-executes it with the recorded input and gets the recorded
        result; a compute step is taken as recorded. An entry that misses
        makes its descendants affected, and validate skips them; it goes on
        with the other entries. Commit when every entry hits and the memo is
        complete; otherwise roll V back and report the deviations."""
        self.event(VALIDATE, "begin V")
        v = self.v = self.binding.begin()
        self.v_snapshot = v.snapshot
        self.binding.savepoint(v, VALIDATE_START)  # for business errors (§8.4)
        affected: set[int] = set()
        deviations: list[int] = []
        missed_db = False  # a db step of this V gave another result

        def deviate(i: int, why: str = "") -> None:
            deviations.append(i)
            affected.add(i)
            if why:
                self.event(VALIDATE, "deviation", memo[i].call, why)

        for i, entry in enumerate(memo.entries):
            call = entry.call
            if entry.depends_on(affected):
                affected.add(i)
                self.event(VALIDATE, "skip", call, "a parent is affected")
                continue
            if entry.result is PENDING:
                deviate(i, "the step never finished")
                continue
            if call.kind is StepKind.COMPUTE:
                if entry.result.is_error:
                    deviate(i, "an error is never reused")
                    continue
                self.event(VALIDATE, "take recorded output", call)
                continue
            self.event(VALIDATE, "replay", call)
            try:
                out = self.execute_db_step(v, call)
            except RetryableDbError as exc:
                tx, self.v = v, None
                self.binding.rollback(tx)  # validate begins a new V next time
                raise ValidationConflict(exc.sqlstate) from exc
            if not out.same_as(entry.result):
                # repair writes the memo anew: the DEBUG log keeps both values.
                self.event(
                    VALIDATE,
                    "miss",
                    call,
                    f"recorded {_show(entry.result)}, now {_show(out)}",
                )
                progressed = self.binding.committed_since(self._read_on.get(call.key.step_id))
                if progressed:
                    self.event(VALIDATE, "others committed since it read", call)
                elif missed_db:
                    # An earlier db step of this V gave another result, and here
                    # it may have changed rows that its recorded run did not;
                    # this step need not descend from it (§3.1) and may read
                    # them, so the miss tells nothing about this step.
                    progressed = None
                self.deviations.record(call, progressed)
                missed_db = True
                deviate(i)
        if memo.outcome is None:
            self.event(VALIDATE, f"the memo ends early at step {len(memo)}")
            deviations.append(len(memo))  # repair continues the run
        if deviations:
            return self._deviation(tuple(deviations))
        assert memo.outcome is not None
        if memo.outcome.kind == "error":
            # The memo holds: the workflow function really fails (§8.4).
            tx, self.v = v, None
            self.binding.rollback(tx)
            raise DoryError(
                Reason.WORKFLOW_ERROR,
                attempt=self.attempt,
                detail=self.canon.decode(memo.outcome.payload),
            )
        return Validation(committed=self.commit(memo.outcome))

    def repair(self, memo: Memo, deviations: tuple[int, ...]) -> None:
        """③ Run the function again outside V, on a new memo: claim the old
        entries of the steps that are not affected by the deviations, reuse
        the old output of an affected compute step whose input is unchanged,
        and execute the other calls (§4.4)."""
        self._run_function(REPAIR, memo, deviations)

    # --- calls from the host: run_db_step and run_compute_step in _runtime --

    def run_db_step(
        self,
        name: str,
        invoke: DbStepInvoker,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        database_url: str,
        parents: Iterable[StepKey] = (),
    ) -> Any:
        """A db step the workflow function called. It runs in a savepoint of
        V or of a transaction outside V, never in a transaction of its own.
        database_url is the database its function expects: it must be the
        business database. parents are further steps it reads, as well as
        those its arguments came from (§3.1)."""
        with self._failing_run():
            if not self.binding.same_database(database_url):
                raise DoryError(
                    Reason.UNSUPPORTED,
                    f"{name}: a db step on another database inside a Dory workflow",
                    attempt=self.attempt,
                )
            return self.call_step(StepKind.DB, name, None, invoke, args, kwargs, None, parents)

    def run_compute_step(
        self,
        name: str,
        options: Optional[DoryStepOptions],
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        retry: RetryPolicy,
        parents: Iterable[StepKey] = (),
    ) -> Any:
        """A compute step the workflow function called. The host must have
        marked it as one (options, possibly empty; Appendix A.4); its
        contract version is the declared one or a digest of its code
        (§7.1). A step without retries of its own gets the settings'
        compute_retry (§7.3). For an async step function this returns a
        coroutine, which runs the step when it is awaited. parents as for
        run_db_step."""
        with self._failing_run():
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
                return self._call_compute_async(name, version, fn, args, kwargs, retry, parents)
            if inspect.iscoroutinefunction(retry.should_retry):
                raise DoryError(Reason.UNSUPPORTED, f"{name}: a sync step with an async should_retry")
            return self.call_step(StepKind.COMPUTE, name, version, fn, args, kwargs, retry, parents)

    def call_step(
        self,
        kind: StepKind,
        name: str,
        version: Optional[str],
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        retry: Optional[RetryPolicy] = None,
        parents: Iterable[StepKey] = (),
    ) -> Any:
        """Handle one step call of the running function, a db step or a
        sync compute step. Returns a decoded copy of the canonical result,
        or raises StepError or ComputeStepError for an error result (§3.4)."""
        call, keys = self._arrive(kind, name, version, fn, args, kwargs, retry, parents)
        return self._hand(call, self._handle(call, keys))

    async def _call_compute_async(
        self,
        name: str,
        version: str,
        fn: Callable[..., Awaitable[Any]],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        retry: RetryPolicy,
        parents: Iterable[StepKey] = (),
    ) -> Any:
        """An async compute step. It gets its step ID now, when it starts;
        other steps may run while it waits for its result (§3.3)."""
        with self._failing_run():
            call, keys = self._arrive(
                StepKind.COMPUTE, name, version, fn, args, kwargs, retry, parents
            )
            taken = self._from_memo(call, keys)
            if taken is not None:
                return self._hand(call, taken)
            run_no = self._run_no
            self.memo.reserve(call, keys)
            self.event(self.phase, "execute", call)
            finished: asyncio.Future[None] = asyncio.get_running_loop().create_future()
            self._in_flight.add(finished)
            token = _executing.set(call)
            try:
                result, cancelled = await self._execute_compute_step_async(call)
            finally:
                _executing.reset(token)
                self._in_flight.discard(finished)
                finished.set_result(None)
            if run_no != self._run_no:
                raise DoryError(Reason.UNSUPPORTED, f"{call.key} outlived its run of the workflow function")
            self.event(self.phase, "result", call, _show(result))
            self.memo.fill(call.key.step_id, result)  # an error is never reused (§7.3)
            if cancelled is not None:
                raise cancelled  # asyncio's cancellation goes on as such
            return self._hand(call, result)

    def _arrive(
        self,
        kind: StepKind,
        name: str,
        version: Optional[str],
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        retry: Optional[RetryPolicy],
        parents: Iterable[StepKey],
    ) -> tuple[StepCall, tuple[StepKey, ...]]:
        """A step call reaches the running function's run: check that it may
        run here, find its parent steps, and give it the next step key. The
        parents are the steps the objects in its arguments came from and
        those the host gave; a db step's also the run's latest earlier db
        step with an effect (§3.1). The step function gets its arguments as
        plain values."""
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
        keys = set(parents)
        if not all(isinstance(k, StepKey) for k in keys):
            raise DoryError(
                Reason.UNSUPPORTED, f"{name}: a parent that is not a step key", attempt=self.attempt
            )
        keys |= self._origins.sources_of((args, kwargs))
        args, kwargs = plain((args, kwargs))
        if kind is StepKind.DB and self._last_effect is not None:
            keys.add(self._last_effect)
        call = self._new_call(kind, name, version, fn, args, kwargs, retry)
        return call, tuple(sorted(keys))

    def _hand(self, call: StepCall, result: StepResult) -> Any:
        if result.error is not None:
            if call.kind is StepKind.COMPUTE:
                raise ComputeStepError(result.error, str(call.key))
            raise StepError(result.error, str(call.key))
        assert result.output is not None
        return self._origins.record(self.canon.decode(result.output), call.key)

    def sources_of(self, value: Any) -> set[StepKey]:
        """The steps the objects in value came from, in the running function's run."""
        return self._origins.sources_of(value) if self._in_run() else set()

    def _in_run(self) -> bool:
        return (
            self.phase is not None
            and self._open
            and _executing.get() is None
            and threading.get_ident() == self._run_thread
        )

    def refuse(self, operation: str) -> None:
        """The workflow function started an operation of the host other than
        a step call: it would have effects outside V (Appendix A.4)."""
        self.fail_run(f"{operation} inside a Dory workflow")

    def fail_run(self, message: str) -> NoReturn:
        """Raise DoryError UNSUPPORTED, which fails the function's run even
        when the function catches it (§3.1)."""
        with self._failing_run():
            raise DoryError(Reason.UNSUPPORTED, message, attempt=self.attempt)
        raise AssertionError("unreachable")

    @contextmanager
    def _failing_run(self) -> Iterator[None]:
        """Around a step call or a refused operation: a DoryError fails the
        function's run even when the function catches it (§3.1). Once one
        has, every later step call of the run raises it again."""
        if self._failure is not None and self._open:
            raise self._failure
        run_no = self._run_no
        try:
            yield
        except DoryError as exc:
            if self._failure is None and self._open and run_no == self._run_no:
                self._failure = exc
            raise

    # --- running the function outside V (prepare and repair) ------------------

    def _run_function(self, phase: str, memo: Memo, deviations: tuple[int, ...] = ()) -> None:
        """Run the function and write its calls into memo anew. Repair
        compares each call with the old entry at its position."""
        old = memo.start_run()
        self.memo, self.phase = memo, phase
        self.early_deviation = self.early_progressed = None
        self._old = old if phase == REPAIR else ()
        self._deviations = frozenset(deviations)
        self._first = min(deviations, default=len(self._old))
        self._affected = set()
        if phase == REPAIR:
            steps = ", ".join(str(i) for i in deviations)
            self.event(phase, f"run the function, deviations at steps {steps}")
        else:
            self.event(phase, "run the function")
        try:
            outcome = self._call_function()
            if len(memo) < self._first:
                raise Nondeterminism(
                    f"the function returned before calling {self._old[len(memo)].call.key}"
                )
            memo.outcome = outcome
        except EarlyEnd as exc:
            memo.end_early()
            self.event(phase, "early end", detail=str(exc))
        except EarlyDeviation as exc:
            memo.end_early()  # as an early end: the old entries past it stay
            self.early_deviation = exc.step_id
            self.event(phase, f"early repair: deviation at step {exc.step_id}")
        finally:
            self.phase = None
        self.event(phase, "memo complete" if memo.complete else "memo incomplete")

    def _call_function(self) -> Outcome:
        """Run the workflow function once from the top, on fresh copies of
        its arguments. Dory signals and DoryError pass through; any other
        exception becomes the outcome. A DoryError raised into the function
        ends the run although the function caught it."""
        self.next_step_id = 0
        self._last_effect = None
        self._db_steps = 0
        self._origins = Origins()
        self._run_no += 1
        self._failure = None
        self._open = True
        args, kwargs = copy.deepcopy((self.args, self.kwargs))
        if inspect.iscoroutinefunction(self.spec.function):
            return self._call_async_function(args, kwargs)
        self._run_thread = threading.get_ident()
        try:
            try:
                output = self.spec.function(*args, **kwargs)
            finally:
                self._open = False
        except DorySignal:
            raise
        except Exception as exc:
            return self._end_of_run(exc)
        return self._end_of_run(None, output)

    def _call_async_function(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Outcome:
        """Run an async workflow function on its event loop and wait for it
        here. The task it runs in copies this thread's context, in which
        this attempt is the current one."""
        loop = self.spec.loop
        coro = self._run_on_loop(args, kwargs)
        if loop is None:
            return asyncio.run(coro)
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        while True:
            try:
                return future.result(timeout=1.0)
            except TimeoutError:
                if loop.is_closed():  # the run can no longer end
                    raise RuntimeError("the event loop of the workflow function closed") from None

    async def _run_on_loop(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Outcome:
        self._run_thread = threading.get_ident()
        try:
            try:
                output = await self.spec.function(*args, **kwargs)
            finally:
                # The run ends when every step it started has finished, as
                # those asyncio.gather left running after an exception.
                while self._in_flight:
                    await asyncio.wait(list(self._in_flight))
                self._open = False
        except DorySignal:
            raise
        except (Exception, asyncio.CancelledError) as exc:
            return self._end_of_run(exc)
        return self._end_of_run(None, output)

    def _end_of_run(self, exc: Optional[BaseException], output: Any = None) -> Outcome:
        """The run's outcome: the function's output or exception, unless a
        DoryError was raised into it, which ends the run instead."""
        if self._failure is not None:
            raise self._failure
        if isinstance(exc, DoryError):
            raise exc
        if exc is not None:
            return self._error_outcome(exc)
        return Outcome("output", self.canon.result_bytes(plain(output)))

    def _from_memo(
        self, call: StepCall, parents: tuple[StepKey, ...]
    ) -> Optional[StepResult]:
        """Repair: the result the call takes from the old memo, written into
        the new one, or None when it must execute (§4.4). Before the first
        deviation the call claims the old entry, which must be the same call.
        After it, a call that is not affected claims it as well; an affected
        compute step reuses the old output when its input is unchanged. A
        call that differs from the old entry, or has none, is affected.
        With repair_mode "prefix" every call from the first deviation on
        is affected and executes: no claim, no reuse."""
        if self.phase != REPAIR:
            return None
        i = call.key.step_id
        old = self._old[i] if i < len(self._old) else None
        if i < self._first:
            if old is None or old.call != call:
                where = f"the memo has {old.call.key}" if old is not None else "the memo ends"
                raise Nondeterminism(f"{call.key} called where {where}")
            return self._take(call, old.result, parents, "claim")
        if self.config.repair_mode == "prefix":
            self._affected.add(i)
            why = "it deviated" if i in self._deviations else "at or after the first deviation"
            self.event(REPAIR, "affected", call, why)
            return None
        same = old is not None and old.call == call and old.result is not PENDING
        if i in self._deviations:
            why = "it deviated"
        elif depends_on(parents, self._affected):
            why = "a parent is affected"
        elif not same:
            why = "its input changed" if old is not None and old.call.key == call.key else "not in the memo"
        else:
            assert old is not None
            return self._take(call, old.result, parents, "claim", "not affected")
        self._affected.add(i)
        self.event(REPAIR, "affected", call, why)
        if same and call.kind is StepKind.COMPUTE and old is not None and not old.result.is_error:
            return self._take(call, old.result, parents, "reuse", "input unchanged")
        return None

    def _take(
        self,
        call: StepCall,
        result: StepResult,
        parents: tuple[StepKey, ...],
        action: str,
        why: str = "",
    ) -> StepResult:
        self.event(REPAIR, action, call, why)
        return self.memo.add(call, result, parents).result

    def _handle(self, call: StepCall, parents: tuple[StepKey, ...]) -> StepResult:
        """Take the call's result from the old memo, or execute it and write
        it into the memo. A db step whose execution changed rows or bound
        handles, executed now or claimed, is a parent of the run's later db
        steps (§3.1)."""
        taken = self._from_memo(call, parents)
        if taken is None and call.kind is StepKind.DB:
            result = self._run_outside_v(call)
            self.event(self.phase, "run outside V", call, _show(result))
            taken = self.memo.add(call, result, parents).result
        if taken is not None:
            if call.kind is StepKind.DB and taken.has_effect:
                self._last_effect = call.key
            return taken
        # An error is recorded too, and never reused (§7.3).
        result = self._execute_compute_step(call)
        self.event(self.phase, "result", call, _show(result))
        return self.memo.add(call, result, parents).result

    def _run_outside_v(self, call: StepCall) -> StepResult:
        """Run a db step of prepare or repair outside V, after this run's
        earlier db steps that changed rows or bound handles (§4.5); its own
        result says whether it did. A conflict or timing error is tried
        again once; a second one ends the run early. After a conflict or a
        lock wait that was given up the attempt waits before either
        (_backoff_outside_v). With early_validation on, the re-executed
        earlier steps are compared with the memo (_check_early)."""
        mode = self.config.early_validation
        entries = self.memo.effect_entries()
        prior = [e.call for e in entries]
        for try_no in range(2):
            misses: list[tuple[MemoEntry, StepResult]] = []

            def stop(i: int, now: StepResult) -> bool:
                if now.same_as(entries[i].result):
                    return False
                misses.append((entries[i], now))
                return mode == "repair"  # observe: compare them all, run the call

            try:
                done = self.binding.run_outside_v(
                    prior, call, self._runner, None if mode == "off" else stop
                )
            except RetryableDbError as exc:
                if exc.sqlstate in (CONFLICT, LOCK_TIMEOUT):
                    self._backoff_outside_v(call, exc.sqlstate)
                if try_no == 1:
                    raise EarlyEnd(f"{call.key} failed outside V with {exc.sqlstate}") from exc
                self.event(self.phase, f"{exc.sqlstate} outside V, try again", call)
                continue
            if mode != "off" and prior:
                self._check_early(call, len(done.earlier) - len(misses), misses)
            assert done.result is not None  # only a miss in repair mode stops it
            self._read_on[call.key.step_id] = done.snapshot
            return done.result
        raise AssertionError("unreachable")

    def _check_early(
        self, call: StepCall, matched: int, misses: list[tuple[MemoEntry, StepResult]]
    ) -> None:
        """Early validation (§4.5): the transaction outside V for call
        re-executed the run's earlier db steps with an effect; log what it
        found. In observe mode that is all. In repair mode the first miss goes
        through the progress rule as a miss in V does: nothing committed
        since the step read fails the workflow with NONDETERMINISTIC_STEP;
        otherwise the run ends here (EarlyDeviation) and repair starts from
        that step without V."""
        self.event(self.phase, "early check", call, f"{matched} steps match")
        for entry, now in misses:
            self.event(
                self.phase, "early miss", entry.call,
                f"recorded {_show(entry.result)}, now {_show(now)}",
            )
        if not misses or self.config.early_validation != "repair":
            return
        missed = misses[0][0].call
        progressed = self.binding.committed_since(self._read_on.get(missed.key.step_id))
        if progressed:
            self.event(self.phase, "others committed since it read", missed)
        self.deviations.record(missed, progressed)
        self.early_progressed = progressed
        raise EarlyDeviation(missed.key.step_id)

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
        longest = min(
            self.config.outside_v_lock_backoff_max_seconds,
            base * 2 ** min(self._backoffs - 1, 30),
        )
        delay = longest * random.uniform(0.5, 1.0)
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
        """Inside V, every entry of the memo having hit: the export hook gets
        the recorded output and V's environment, the handles V's db steps
        bound, and returns the output to commit. The memo keeps the output as
        recorded, so a validate that runs again exports again, with its own
        V. A hook that raises rolls V back and fails the workflow with
        WORKFLOW_ERROR, as an error of the workflow function does once
        validate has confirmed the memo (§8.4): nothing commits. What makes a
        hook fail is mostly in the recorded output itself, such as a
        reference to a handle no step bound, which another V would not
        change."""
        assert self.spec.export is not None
        try:
            output = self.spec.export(self.canon.decode(outcome.payload), MappingProxyType(tx.env))
            exported = Outcome("output", self.canon.result_bytes(plain(output)))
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
        """What the attempt did, at DEBUG: "Dory refund-0001 a1 VALIDATE replay 3:read_refund_total"."""
        key = f" {call.key}" if call is not None else ""
        more = f": {detail}" if detail else ""
        logger.debug(
            f"Dory {self.execution.workflow_id} a{self.attempt} {phase} {action}{key}{more}"
        )

    def _failed_try(self, call: StepCall, tries: int, exc: Exception) -> None:
        error = _step_error(exc)
        self.event(self.phase, f"try {tries} failed", call, f"{error.category}: {error.message}")

    def _deviation(self, deviations: tuple[int, ...]) -> Validation:
        """Roll V back, confirmed, before repair may execute a compute step (§4.4)."""
        assert self.v is not None
        if len(deviations) == 1:
            self.event(VALIDATE, f"deviation at step {deviations[0]}: roll back V")
        else:
            steps = ", ".join(str(i) for i in deviations)
            self.event(VALIDATE, f"deviations at steps {steps}: roll back V")
        tx, self.v = self.v, None
        self.binding.rollback_confirmed(tx)
        return Validation(deviations=deviations)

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
                "args": plain(list(exc.args)),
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


def _step_error(exc: BaseException) -> CanonicalError:
    text = str(exc).strip()
    return CanonicalError(
        category=type(exc).__name__,
        sqlstate=None,
        constraint=None,
        object_name=None,
        message=text.splitlines()[0] if text else type(exc).__name__,
    )
