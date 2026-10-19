"""One attempt of an AoD workflow (design §4.1): prepare, then validate and
repair in turn until validate commits.

    trace = attempt.prepare()                       # run the function outside V
    result = attempt.validate(trace)                # short SERIALIZABLE transaction V
    while not committed:
        trace = attempt.repair(trace, result.deviation)   # outside V, from the deviation on
        result = attempt.validate(trace)

The workflow function calls two kinds of DBOS step, and AoD handles each call:

    transaction  an @ds.transaction() function. In prepare and repair it runs
                 outside V, in a transaction that is rolled back; in
                 validate in a savepoint of V; never in a database
                 transaction of its own that commits.
    step         an @DBOS.step(aod={"version": v}) function, usually one model
                 call. It executes with no database transaction open.

prepare runs the function from the top. Each transaction runs outside V:
in a new database transaction that first re-executes this run's earlier
transactions, so it sees the run's own writes, and is then rolled back
(§4.5). Steps execute. The calls form a trace, and every call is recorded
as a step output.

validate opens V and replays the trace's transactions in it, comparing each
result with the recorded one; steps are taken as recorded. When every result
matches and the function ran to the end, it commits V with the workflow's
outcome. Otherwise it rolls V back and reports where the trace first
differs: the deviation.

repair runs the function again outside V. The calls before the deviation are
claimed from the trace in order and not executed; from the deviation on,
every call executes again: transactions outside V, steps with no lookup of
recorded outputs. The step outputs thus roll back to the
deviation. The result is a new trace for the next validate.

While an attempt runs, DBOSContext.aod is the Attempt: SQLAlchemyDatasource.
run_tx_step sends each transaction call to Attempt.run_tx_step, and the
@DBOS.step wrapper and DBOS.run_step send each step call to Attempt.run_step.
"""

from __future__ import annotations

import copy
import dataclasses
import inspect
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Optional, TypeVar

from .._logger import dbos_logger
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
from ._log import LogEntry, StepLog, Trace
from ._status import BudgetKind, WorkflowStatusStore
from ._step_outputs import StepOutputStore
from ._types import (
    AodStepOptions,
    Invocation,
    IsolationLevel,
    Outcome,
    RetryPolicy,
    StepCall,
    StepKey,
    StepKind,
    StepResult,
    WorkflowExecution,
    WorkflowSpec,
    WorkflowStatusString,
)

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

    from .._context import DBOSContext

R = TypeVar("R")

# Part of every step's contract version (§7.1).
AOD_VERSION = "aod/1.6-dbos"
# Savepoint taken when V begins; a business error rolls back to it (§8.4).
VALIDATE_START = "aod_validate_start"

PREPARE, VALIDATE, REPAIR = "PREPARE", "VALIDATE", "REPAIR"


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
    """What validate found: the commit, or the position of the first call
    that differs (len(entries) when every call matched but the trace is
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
        dbos_ctx: DBOSContext,
        binding: DatabaseBinding,
        outputs: StepOutputStore,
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
        self.dbos_ctx = dbos_ctx
        self.binding = binding
        self.outputs = outputs
        self.status = status
        self.canon = canon
        self.config = config
        self.deviations = deviations
        self.log = StepLog(0)
        self.phase: Optional[str] = None  # PREPARE or REPAIR while the function runs
        self.prefix: tuple[LogEntry, ...] = ()  # calls repair claims before executing
        self.claimed = 0
        self.v: Optional[BusinessTx] = None
        self.next_step_id = 0  # reset for each run of the function (§3.3)
        self.executing: Optional[StepCall] = None  # step whose function is running now

    # --- the three phases -----------------------------------------------------

    @contextmanager
    def entered(self) -> Iterator[Attempt]:
        """Make this attempt DBOSContext.aod for its duration, and roll back
        V if an error left it open."""
        self.dbos_ctx.aod = self
        try:
            yield self
        finally:
            self.dbos_ctx.aod = None
            if self.v is not None:
                self.binding.rollback(self.v)

    def prepare(self) -> Trace:
        """① Run the function from the top outside V (§4.4, §4.5)."""
        return self._run_function(PREPARE, ())

    def validate(self, trace: Trace) -> Validation:
        """② Open V and replay the trace's transactions in it (§4.2); steps
        are taken as recorded. Commit when every result matches and the trace
        is complete; otherwise roll V back and report the deviation."""
        self.event(VALIDATE, "begin V")
        v = self.v = self.binding.begin(IsolationLevel.SERIALIZABLE, label="V")
        self.binding.savepoint(v, VALIDATE_START)  # for business errors (§8.4)
        for i, entry in enumerate(trace.entries):
            call = entry.call
            if call.kind is StepKind.STEP:
                if entry.result.is_error:
                    return self._deviation(i)  # an error is never reused
                self.event(VALIDATE, "take recorded output", call)
                continue
            self.event(VALIDATE, "replay", call)
            try:
                out = self.execute_transaction(v, call)
            except RetryableDbError as exc:
                raise ValidationConflict(exc.sqlstate) from exc
            if not out.same_as(entry.result):
                self.event(VALIDATE, "differs", call)
                self.deviations.record(call)
                return self._deviation(i)
        if trace.outcome is None:
            return self._deviation(len(trace.entries))  # repair continues the run
        if trace.outcome.kind == "error":
            # The trace holds: the workflow function really fails (§8.4).
            tx, self.v = v, None
            self.binding.rollback(tx)
            raise AodError(
                Reason.WORKFLOW_ERROR,
                attempt=self.attempt,
                detail=self.canon.decode(trace.outcome.payload),
            )
        return Validation(committed=self.commit(trace.outcome))

    def repair(self, trace: Trace, deviation: int) -> Trace:
        """③ Run the function again outside V: claim the calls before the
        deviation from the trace, execute from the deviation on (§4.3)."""
        return self._run_function(REPAIR, trace.entries[:deviation])

    # --- calls from DBOS: run_tx_step, the @DBOS.step wrapper, DBOS.run_step --

    def run_tx_step(
        self,
        engine: Engine,
        name: str,
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> Any:
        """A transaction the workflow function called (from
        SQLAlchemyDatasource.run_tx_step). Its declared isolation level does
        not apply: it runs in a savepoint of V or of a transaction outside V."""
        if not self.binding.same_database(engine):
            raise AodError(
                Reason.UNSUPPORTED,
                f"{name}: a datasource on another database inside an AoD workflow",
                attempt=self.attempt,
            )
        return self.call_step(StepKind.TRANSACTION, name, None, fn, args, kwargs)

    def run_step(
        self,
        name: str,
        options: Optional[AodStepOptions],
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        retry: RetryPolicy,
    ) -> Any:
        """A step the workflow function called (from the @DBOS.step wrapper
        or DBOS.run_step). Only a step declared with aod={"version": v} is
        allowed (Appendix A.4)."""
        if options is None or "version" not in options:
            raise AodError(
                Reason.UNSUPPORTED,
                f'{name}: a step in an AoD workflow needs aod={{"version": ...}}',
                attempt=self.attempt,
            )
        if inspect.iscoroutinefunction(fn) or inspect.iscoroutinefunction(
            retry.should_retry
        ):
            raise AodError(Reason.UNSUPPORTED, f"{name}: async steps in AoD workflows")
        return self.call_step(
            StepKind.STEP, name, options["version"], fn, args, kwargs, retry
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
        copy of the canonical result, or raises StepError for a
        transaction's error result (§3.4, §4.6); the step log notes which
        step the value came from, to find later calls' parent steps (§3.1).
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
        parents = self.log.parents_of(args, kwargs)
        call = self._new_call(kind, name, version, fn, args, kwargs, retry)
        result = self._handle(call, parents)
        if result.error is not None:
            raise StepError(self.log.handed(result.error, call.key), str(call.key))
        assert result.output is not None
        return self.log.handed(self.canon.decode(result.output), call.key)

    def refuse_dbos_operation(self) -> None:
        """Called by DBOSContext when the workflow function starts any other
        DBOS operation: a child workflow, enqueue, send, recv, sleep,
        set_event, ... They all have effects outside V (Appendix A.4)."""
        raise AodError(
            Reason.UNSUPPORTED,
            "DBOS operations other than @ds.transaction() and "
            "@DBOS.step(aod=...) inside an AoD workflow",
            attempt=self.attempt,
        )

    # --- running the function outside V (prepare and repair) ------------------

    def _run_function(self, phase: str, prefix: tuple[LogEntry, ...]) -> Trace:
        self.phase, self.prefix, self.claimed = phase, prefix, 0
        self.log = StepLog(self.outputs.new_trace(self.execution))
        self.event(phase, f"run the function, trace {self.log.trace_no}")
        try:
            outcome = self._call_function()
            if self.claimed < len(prefix):
                raise Nondeterminism(
                    f"the function returned before calling {prefix[self.claimed].call.key}"
                )
            trace = self.log.snapshot(outcome)
        except EarlyEnd:
            self.event(phase, "early end")
            trace = self.log.snapshot(None)
        finally:
            self.phase = None
        self.event(phase, "trace complete" if trace.complete else "trace incomplete")
        return trace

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
        """Claim the call from the prefix, or execute it."""
        if self.claimed < len(self.prefix):
            entry = self.prefix[self.claimed]
            if entry.call != call:
                raise Nondeterminism(f"{call.key} called where the trace has {entry.call.key}")
            self.claimed += 1
            self.event(REPAIR, "claim", call)
            return self._record(call, entry.result, parents)
        if call.kind is StepKind.TRANSACTION:
            self.event(self.phase, "run outside V", call)
            return self._record(call, self._run_outside_v(call), parents)
        # Prepare and repair look nothing up: the step outputs are this run's
        # record, rolled back to the deviation in repair (§4.4, §7).
        result, exc = self._execute_step(call)
        self._record(call, result, parents)
        if exc is not None:
            raise exc  # recorded with its error, never reused (§7.3)
        return result

    def _run_outside_v(self, call: StepCall) -> StepResult:
        """Run a transaction of prepare or repair outside V, after this run's
        earlier transactions (§4.5). A conflict or timing error is tried
        again once; a second one ends the run early."""
        prior = self.log.transactions()
        for try_no in range(2):
            try:
                return self.binding.run_outside_v(prior, call, self._runner)
            except RetryableDbError as exc:
                if try_no == 1:
                    raise EarlyEnd(f"{call.key} failed outside V with {exc.sqlstate}") from exc
        raise AssertionError("unreachable")

    def _execute_step(self, call: StepCall) -> tuple[StepResult, Optional[BaseException]]:
        """Take budget and execute the step with its retry policy (§7.3).
        No database transaction is open: V is closed, and a transaction
        outside V ends before its call returns (§1.2)."""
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

    def _record(
        self, call: StepCall, result: StepResult, parents: tuple[StepKey, ...]
    ) -> StepResult:
        """Record the call as a step output, then add it to the log."""
        contract = self.contract_version(call) if call.kind is StepKind.STEP else None
        self.outputs.record(
            self.execution, self.log.trace_no, call, contract, self.input_hash(call), result
        )
        return self.log.add(call, result, parents).result

    # --- shared ---------------------------------------------------------------

    def execute_transaction(self, tx: BusinessTx, call: StepCall) -> StepResult:
        """Run one transaction in a savepoint of tx (V)."""
        return self.binding.run_in_savepoint(tx, call, self._runner(call))

    def _runner(self, call: StepCall) -> StepRunner:
        """Runs the transaction's function on fresh copies of its arguments,
        with ds.sql_session() returning the controlled session."""
        inv = call.invocation
        ctx = self.dbos_ctx

        def runner(session: Any) -> Any:
            ctx.sync_ds_session, self.executing = session, call
            try:
                return inv.fn(*copy.deepcopy(inv.args), **copy.deepcopy(inv.kwargs))
            finally:
                ctx.sync_ds_session, self.executing = None, None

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
                tx, self.execution, WorkflowStatusString.ERROR, outcome, Reason.BUSINESS_ERROR
            )
        else:
            self.binding.commit(tx, self.execution, WorkflowStatusString.SUCCESS, outcome)
        return Committed(outcome, self.attempt)

    def event(self, phase: Optional[str], action: str, call: Optional[StepCall] = None) -> None:
        """What the attempt did, at DEBUG: "AoD refund-0001 a1 VALIDATE replay 3:read_refund_total"."""
        key = f" {call.key}" if call is not None else ""
        dbos_logger.debug(
            f"AoD {self.execution.workflow_id} a{self.attempt} {phase} {action}{key}"
        )

    def _deviation(self, index: int) -> Validation:
        """Roll V back, confirmed, before repair may execute a step (§4.4)."""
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
        if kind is StepKind.TRANSACTION:
            # Transactions are executed again later; keep a private copy of the arguments.
            inv = Invocation(fn, copy.deepcopy(args), copy.deepcopy(kwargs))
        else:
            inv = Invocation(fn, args, kwargs, retry)
        return StepCall(key, kind, name, version, input_bytes, inv)

    def _error_outcome(self, exc: Exception) -> Outcome:
        """A transaction's error result re-raised by the function, or a
        declared business exception, is a business error (§8.4); any other
        exception is the workflow's error."""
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
    """Call fn, retrying exceptions as a DBOS step with the same options does."""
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


def _step_error(exc: BaseException) -> CanonicalError:
    text = str(exc).strip()
    return CanonicalError(
        category=type(exc).__name__,
        sqlstate=None,
        constraint=None,
        object_name=None,
        message=text.splitlines()[0] if text else type(exc).__name__,
    )
