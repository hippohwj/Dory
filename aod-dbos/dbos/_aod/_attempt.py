"""One attempt of an AoD workflow (design §4.1): prepare, then validate and
repair in turn until validate commits.

    memo = attempt.prepare()                        # run the function outside V
    result = attempt.validate(memo)                 # short SERIALIZABLE transaction V
    while not committed:
        attempt.repair(memo, result.deviation)      # outside V, overwrite from the deviation on
        result = attempt.validate(memo)

The workflow function calls two kinds of step, and AoD handles each call:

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
transaction AoD opens is SERIALIZABLE; V differs only in that it commits.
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
run_db_step and run_compute_step in _runtime.
"""

from __future__ import annotations

import copy
import dataclasses
import inspect
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Callable, Optional, TypeVar

from ._binding import BusinessTx, DatabaseBinding, StepRunner
from ._codec import Canonicalizer
from ._config import AodConfig
from ._errors import (
    AodError,
    AodSignal,
    CanonicalError,
    EarlyEnd,
    Nondeterminism,
    Reason,
    RetryableDbError,
    StepError,
    ValidationConflict,
)
from ._memo import Memo
from ._memo_store import MemoStore
from ._status import BudgetKind, WorkflowStatusStore
from ._types import (
    AodStepOptions,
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

# Part of every step's contract version (§7.1).
AOD_VERSION = "aod/1.7-dbos"
# Savepoint taken when V begins; a business error rolls back to it (§8.4).
VALIDATE_START = "aod_validate_start"

PREPARE, VALIDATE, REPAIR = "PREPARE", "VALIDATE", "REPAIR"

# The attempt running in this context, set by Attempt.entered().
_current: ContextVar[Optional[Attempt]] = ContextVar("aod_attempt", default=None)


def current_attempt() -> Optional[Attempt]:
    return _current.get()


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
            raise AodError(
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
        memo_store: MemoStore,
        status: WorkflowStatusStore,
        canon: Canonicalizer,
        config: AodConfig,
        deviations: DeviationTracker,
    ) -> None:
        self.attempt = attempt
        self.execution = execution
        self.spec = spec
        self.args = args
        self.kwargs = kwargs
        self.binding = binding
        self.memo_store = memo_store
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
        self.executing: Optional[StepCall] = None  # step whose function is running now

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
            if call.kind is StepKind.COMPUTE:
                if entry.result.is_error:
                    return self._deviation(i)  # an error is never reused
                self.event(VALIDATE, "take recorded output", call)
                continue
            self.event(VALIDATE, "replay", call)
            try:
                out = self.execute_db_step(v, call)
            except RetryableDbError as exc:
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
            return self._deviation(len(memo))  # repair continues the run
        if memo.outcome.kind == "error":
            # The memo holds: the workflow function really fails (§8.4).
            tx, self.v = v, None
            self.binding.rollback(tx)
            raise AodError(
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
        if not self.binding.same_database(database_url):
            raise AodError(
                Reason.UNSUPPORTED,
                f"{name}: a db step on another database inside an AoD workflow",
                attempt=self.attempt,
            )
        return self.call_step(StepKind.DB, name, None, invoke, args, kwargs)

    def run_compute_step(
        self,
        name: str,
        options: Optional[AodStepOptions],
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        retry: RetryPolicy,
    ) -> Any:
        """A compute step the workflow function called. It must declare a
        contract version (Appendix A.4)."""
        if options is None or "version" not in options:
            raise AodError(
                Reason.UNSUPPORTED,
                f"{name}: a compute step in an AoD workflow needs a version",
                attempt=self.attempt,
            )
        if inspect.iscoroutinefunction(fn) or inspect.iscoroutinefunction(
            retry.should_retry
        ):
            raise AodError(Reason.UNSUPPORTED, f"{name}: async compute steps in AoD workflows")
        return self.call_step(
            StepKind.COMPUTE, name, options["version"], fn, args, kwargs, retry
        )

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
        """Handle one step call of the running function. Returns a decoded
        copy of the canonical result, or raises StepError for a db step's
        error result (§3.4, §4.6); the memo notes which step
        the value came from, to find later calls' parent steps (§3.1).
        Parallel groups (§3.3) are not implemented: calls are handled one
        at a time."""
        if self.executing is not None:
            raise AodError(
                Reason.UNSUPPORTED,
                f"{name} called inside step {self.executing.function_name}",
                attempt=self.attempt,
            )
        if self.phase is None:
            raise AodError(Reason.UNSUPPORTED, f"{name} called outside the workflow function")
        parents = self.memo.parents_of(args, kwargs)
        call = self._new_call(kind, name, version, fn, args, kwargs, retry)
        result = self._handle(call, parents)
        if result.error is not None:
            raise StepError(self.memo.handed(result.error, call.key), str(call.key))
        assert result.output is not None
        return self.memo.handed(self.canon.decode(result.output), call.key)

    def refuse(self, operation: str) -> None:
        """The workflow function started an operation of the host other than
        a step call: it would have effects outside V (Appendix A.4)."""
        raise AodError(
            Reason.UNSUPPORTED, f"{operation} inside an AoD workflow", attempt=self.attempt
        )

    # --- running the function outside V (prepare and repair) ------------------

    def _run_function(self, phase: str, memo: Memo, keep: int) -> None:
        """Run the function on memo: keep its first `keep` entries for the
        function to claim, and write every later call over the rest."""
        memo.start_run(keep)
        self.memo_store.truncate(self.execution, keep)
        self.memo, self.phase, self.keep, self.claimed = memo, phase, keep, 0
        self.event(phase, f"run the function, keep {keep} memo entries")
        try:
            outcome = self._call_function()
            if self.claimed < keep:
                raise Nondeterminism(
                    f"the function returned before calling {memo[self.claimed].call.key}"
                )
            memo.outcome = outcome
        except EarlyEnd:
            self.event(phase, "early end")
        finally:
            self.phase = None
        self.event(phase, "memo complete" if memo.complete else "memo incomplete")

    def _call_function(self) -> Outcome:
        """Run the workflow function once from the top, on fresh copies of
        its arguments. AoD signals and AodError pass through; any other
        exception becomes the outcome."""
        self.next_step_id = 0
        args, kwargs = copy.deepcopy((self.args, self.kwargs))
        try:
            output = self.spec.function(*args, **kwargs)
        except (AodSignal, AodError):
            raise
        except Exception as exc:
            return self._error_outcome(exc)
        return Outcome("output", self.canon.result_bytes(output))

    def _handle(self, call: StepCall, parents: tuple[StepKey, ...]) -> StepResult:
        """Claim the call from the kept memo entries, or execute it and write
        it into the memo."""
        if self.claimed < self.keep:
            entry = self.memo[self.claimed]
            if entry.call != call:
                raise Nondeterminism(f"{call.key} called where the memo has {entry.call.key}")
            self.claimed += 1
            self.event(REPAIR, "claim", call)
            return entry.result
        if call.kind is StepKind.DB:
            self.event(self.phase, "run outside V", call)
            return self._write(call, self._run_outside_v(call), parents)
        # Prepare and repair look nothing up: past the kept entries, every
        # call executes and overwrites the memo (§4.4, §7).
        result, exc = self._execute_compute_step(call)
        self._write(call, result, parents)
        if exc is not None:
            raise exc  # written with its error, never reused (§7.3)
        return result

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
        raise AssertionError("unreachable")

    def _execute_compute_step(
        self, call: StepCall
    ) -> tuple[StepResult, Optional[BaseException]]:
        """Take budget and execute the compute step with its retry policy
        (§7.3). No database transaction is open: V is closed, and a
        transaction outside V ends before its call returns (§1.2)."""
        self.status.reserve(self.execution, BudgetKind.STEP_EXECUTION)
        self.event(self.phase, "execute", call)
        inv = call.invocation

        def execute() -> bytes:
            self.executing = call
            try:
                return self.canon.result_bytes(inv.fn(*inv.args, **inv.kwargs))
            finally:
                self.executing = None

        try:
            return StepResult(output=call_with_retry(execute, inv.retry)), None
        except Exception as exc:
            return StepResult(error=_step_error(exc)), exc

    def _write(
        self, call: StepCall, result: StepResult, parents: tuple[StepKey, ...]
    ) -> StepResult:
        """Write the call to aod_meta.memo, then add it to the memo."""
        contract = self.contract_version(call) if call.kind is StepKind.COMPUTE else None
        self.memo_store.write(self.execution, call, contract, self.input_hash(call), result)
        return self.memo.add(call, result, parents).result

    # --- shared ---------------------------------------------------------------

    def execute_db_step(self, tx: BusinessTx, call: StepCall) -> StepResult:
        """Run one db step in a savepoint of tx (V)."""
        return self.binding.run_in_savepoint(tx, call, self._runner(call))

    def _runner(self, call: StepCall) -> StepRunner:
        """Runs the db step's function through the host's invoker, on fresh
        copies of its arguments, with the controlled session."""
        inv = call.invocation

        def runner(session: Any) -> Any:
            self.executing = call
            try:
                return inv.fn(session, copy.deepcopy(inv.args), copy.deepcopy(inv.kwargs))
            finally:
                self.executing = None

        return runner

    def contract_version(self, call: StepCall) -> str:
        # FAKE: the semantic-configuration fingerprint of §7.1 is not included.
        return f"{call.version}|{AOD_VERSION}|{self.canon.codec.name}"

    def input_hash(self, call: StepCall) -> bytes:
        return self.canon.digest(call.input_bytes)

    def commit(self, outcome: Outcome) -> Committed:
        """Commit V with the workflow's outcome (§8.3). A business error first
        undoes the workflow's writes and is committed as ERROR (§8.4)."""
        assert self.v is not None
        tx, self.v = self.v, None
        self.event(VALIDATE, "commit")
        if outcome.kind == "business_error":
            self.binding.rollback_to_savepoint(tx, VALIDATE_START)
            self.binding.commit(
                tx, self.execution, WorkflowStatus.ERROR, outcome, Reason.BUSINESS_ERROR
            )
        else:
            self.binding.commit(tx, self.execution, WorkflowStatus.SUCCESS, outcome)
        return Committed(outcome, self.attempt)

    def event(
        self,
        phase: Optional[str],
        action: str,
        call: Optional[StepCall] = None,
        detail: str = "",
    ) -> None:
        """What the attempt did, at DEBUG: "AoD refund-0001 a1 VALIDATE replay 3:read_refund_total"."""
        key = f" {call.key}" if call is not None else ""
        more = f": {detail}" if detail else ""
        logger.debug(
            f"AoD {self.execution.workflow_id} a{self.attempt} {phase} {action}{key}{more}"
        )

    def _deviation(self, index: int) -> Validation:
        """Roll V back, confirmed, before repair may execute a compute step (§4.4)."""
        assert self.v is not None
        self.event(VALIDATE, f"deviation at step {index}: roll back V")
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

    def _error_outcome(self, exc: Exception) -> Outcome:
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
    """Call fn, retrying exceptions as the retry policy says."""
    if retry is None or not retry.retries_allowed:
        return fn()
    delay = retry.interval_seconds
    attempts = max(retry.max_attempts, 1)
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:
            if attempt == attempts or (
                retry.should_retry is not None and not retry.should_retry(exc)
            ):
                raise
            time.sleep(delay)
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
