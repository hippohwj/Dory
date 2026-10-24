"""One attempt of a Dory workflow (design §4.1): prepare, then validate and
repair in turn until validate commits.

    memo = attempt.prepare()                        # run the function outside V
    result = attempt.validate(memo)                 # short SERIALIZABLE transaction V
    while not committed:
        attempt.repair(memo, result.deviation)      # outside V, overwrite from the deviation on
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
transaction that first re-executes this run's earlier db steps, so it sees
the run's own writes, and is then rolled back (§4.5). Every business
transaction Dory opens is SERIALIZABLE; V differs only in that it commits.
Compute steps execute.

validate opens V and checks the memo entry by entry: a db step hits when V
re-executes it with the recorded input and gets the recorded result; a
compute step is taken as recorded. When every entry hits and the function
ran to the end, it commits V with the workflow's outcome. Otherwise it rolls
V back and reports the first entry that missed: the deviation.

repair runs the function again outside V. It keeps the memo entries before
the deviation, which the function claims in order without executing them,
and overwrites the memo from the deviation on: every call executes again,
db steps outside V, compute steps with no lookup. Then validate checks the
memo again.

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
import threading
import time
from collections.abc import Awaitable, Coroutine, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Callable, Optional, TypeVar

from ._binding import BusinessTx, DatabaseBinding, StepRunner
from ._codec import Canonicalizer
from ._config import DoryConfig
from ._contract import step_version
from ._errors import (
    DoryError,
    DorySignal,
    CanonicalError,
    CommitOutcomeUnknown,
    ComputeStepError,
    EarlyEnd,
    Nondeterminism,
    Reason,
    RetryableDbError,
    StepError,
    ValidationConflict,
)
from ._memo import PENDING, Memo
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
    """Counts deviations per (function name, canonical input) over all
    attempts of a workflow; past the limit the workflow fails with
    NONDETERMINISTIC_STEP (§8.6)."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._counts: dict[tuple[str, bytes], int] = {}

    def record(self, call: StepCall) -> None:
        k = (call.function_name, call.input_bytes)
        self._counts[k] = self._counts.get(k, 0) + 1
        if self._counts[k] >= self._limit:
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
    """What validate found: the commit, or the step_id of the first entry
    that missed (len(memo) when every entry hit but the memo is
    incomplete)."""

    committed: Optional[Committed] = None
    deviation: Optional[int] = None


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
        self.keep = 0  # memo entries repair claims before executing
        self.claimed = 0
        self.v: Optional[BusinessTx] = None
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
        self._run_function(PREPARE, memo, 0)
        return memo

    def validate(self, memo: Memo) -> Validation:
        """② Open V and check the memo entry by entry (§4.3): a db step hits
        when V re-executes it with the recorded input and gets the recorded
        result; a compute step is taken as recorded. Commit when every entry
        hits and the memo is complete; otherwise roll V back and report the
        deviation."""
        self.event(VALIDATE, "begin V")
        v = self.v = self.binding.begin()
        self.binding.savepoint(v, VALIDATE_START)  # for business errors (§8.4)
        for i, entry in enumerate(memo.entries):
            call = entry.call
            if entry.result is PENDING:
                return self._deviation(i, "the step never finished")
            if call.kind is StepKind.COMPUTE:
                if entry.result.is_error:
                    return self._deviation(i, "an error is never reused")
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
                # repair overwrites the entry: the DEBUG log keeps both values.
                self.event(
                    VALIDATE,
                    "miss",
                    call,
                    f"recorded {_show(entry.result)}, now {_show(out)}",
                )
                self.deviations.record(call)
                return self._deviation(i)
        if memo.outcome is None:
            return self._deviation(len(memo), "the memo ends early")  # repair continues the run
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

    def repair(self, memo: Memo, deviation: int) -> None:
        """③ Run the function again outside V: keep the memo entries before
        the deviation, which the function claims, and overwrite the memo from
        the deviation on (§4.4)."""
        self._run_function(REPAIR, memo, deviation)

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
        with self._failing_run():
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
        call, parents = self._arrive(kind, name, version, fn, args, kwargs, retry)
        return self._hand(call, self._handle(call, parents))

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
        with self._failing_run():
            call, parents = self._arrive(StepKind.COMPUTE, name, version, fn, args, kwargs, retry)
            if self.claimed < self.keep:
                return self._hand(call, self._claim(call))
            run_no = self._run_no
            self.memo.reserve(call, parents)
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
    ) -> tuple[StepCall, tuple[StepKey, ...]]:
        """A step call reaches the running function's run: check that it may
        run here and give it the next step key. The memo notes which step
        each value handed to the function came from, to find the call's
        parent steps (§3.1)."""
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
        parents = self.memo.parents_of(args, kwargs)
        return self._new_call(kind, name, version, fn, args, kwargs, retry), parents

    def _hand(self, call: StepCall, result: StepResult) -> Any:
        if result.error is not None:
            error = self.memo.handed(result.error, call.key)
            if call.kind is StepKind.COMPUTE:
                raise ComputeStepError(error, str(call.key))
            raise StepError(error, str(call.key))
        assert result.output is not None
        return self.memo.handed(self.canon.decode(result.output), call.key)

    def refuse(self, operation: str) -> None:
        """The workflow function started an operation of the host other than
        a step call: it would have effects outside V (Appendix A.4)."""
        with self._failing_run():
            raise DoryError(
                Reason.UNSUPPORTED, f"{operation} inside a Dory workflow", attempt=self.attempt
            )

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

    def _run_function(self, phase: str, memo: Memo, keep: int) -> None:
        """Run the function on memo: keep its first `keep` entries for the
        function to claim, and write every later call over the rest."""
        memo.start_run(keep)
        self.memo, self.phase, self.keep, self.claimed = memo, phase, keep, 0
        self.event(phase, f"run the function, keep {keep} memo entries")
        try:
            outcome = self._call_function()
            if self.claimed < keep:
                raise Nondeterminism(
                    f"the function returned before calling {memo[self.claimed].call.key}"
                )
            memo.outcome = outcome
        except EarlyEnd as exc:
            self.event(phase, "early end", detail=str(exc))
        finally:
            self.phase = None
        self.event(phase, "memo complete" if memo.complete else "memo incomplete")

    def _call_function(self) -> Outcome:
        """Run the workflow function once from the top, on fresh copies of
        its arguments. Dory signals and DoryError pass through; any other
        exception becomes the outcome. A DoryError raised into the function
        ends the run although the function caught it."""
        self.next_step_id = 0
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
        return Outcome("output", self.canon.result_bytes(output))

    def _claim(self, call: StepCall) -> StepResult:
        """Repair: the call takes the next kept memo entry, which must be the
        same call (§4.4)."""
        entry = self.memo[self.claimed]
        if entry.call != call:
            raise Nondeterminism(f"{call.key} called where the memo has {entry.call.key}")
        self.claimed += 1
        self.event(REPAIR, "claim", call)
        return entry.result

    def _handle(self, call: StepCall, parents: tuple[StepKey, ...]) -> StepResult:
        """Claim the call from the kept memo entries, or execute it and write
        it into the memo."""
        if self.claimed < self.keep:
            return self._claim(call)
        if call.kind is StepKind.DB:
            result = self._run_outside_v(call)
            self.event(self.phase, "run outside V", call, _show(result))
            return self.memo.add(call, result, parents).result
        # Prepare and repair look nothing up: past the kept entries, every
        # call executes and overwrites the memo (§4.4, §7). An error is
        # recorded too, and never reused (§7.3).
        result = self._execute_compute_step(call)
        self.event(self.phase, "result", call, _show(result))
        return self.memo.add(call, result, parents).result

    def _run_outside_v(self, call: StepCall) -> StepResult:
        """Run a db step of prepare or repair outside V, after this run's
        earlier db steps (§4.5). A conflict or timing error is tried again
        once; a second one ends the run early."""
        prior = self.memo.db_steps()
        for try_no in range(2):
            try:
                return self.binding.run_outside_v(prior, call, self._runner)
            except RetryableDbError as exc:
                if try_no == 1:
                    raise EarlyEnd(f"{call.key} failed outside V with {exc.sqlstate}") from exc
                self.event(self.phase, f"{exc.sqlstate} outside V, try again", call)
        raise AssertionError("unreachable")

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
        validate runs again on the same memo, if it did not."""
        assert self.v is not None
        tx, self.v = self.v, None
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

    def _deviation(self, index: int, why: str = "") -> Validation:
        """Roll V back, confirmed, before repair may execute a compute step (§4.4)."""
        assert self.v is not None
        because = f" ({why})" if why else ""
        self.event(VALIDATE, f"deviation at step {index}{because}: roll back V")
        tx, self.v = self.v, None
        self.binding.rollback_confirmed(tx)
        return Validation(deviation=index)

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
        else:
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


def _step_error(exc: BaseException) -> CanonicalError:
    text = str(exc).strip()
    return CanonicalError(
        category=type(exc).__name__,
        sqlstate=None,
        constraint=None,
        object_name=None,
        message=text.splitlines()[0] if text else type(exc).__name__,
    )
