"""One round of an AoD request (design §4.1): ① prepare, ② validate, ③ repair.

    trace = rnd.prepare()             # body in the local write buffer, real computes
    committed = rnd.validate(trace)   # replay the trace's db steps in V
    committed = rnd.repair()          # body again, in the same V, from the deviation

prepare runs the body from the top. db steps run in the local write
buffer and are never committed; computes come from the memo or the model,
with no transaction open. Its step log is the candidate trace.

validate opens V and replays the trace's db steps in it, comparing each
result with the recorded one. It commits when every result matches and
the body ran to the end.

repair runs the body again in the same V. Steps validate already replayed
are claimed in order; from the first deviation on, db steps run in V and
computes come from the memo. It commits when the body finishes. A compute
the memo does not have stops it: V is rolled back and the next round starts
with prepare.

While a round runs, DBOSContext.aod is the Round: the three DBOS dispatch
points send the body's step calls to call_db and call_compute, which hand
them to the phase that is running the body.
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
from ._binding import BusinessTx, DatabaseBinding
from ._codec import Canonicalizer
from ._config import AodConfig
from ._errors import (
    AodError,
    CanonicalError,
    EndRound,
    EarlyEnd,
    NeedsPrepare,
    Reason,
    RetryableDbError,
    RoundSignal,
    StepError,
)
from ._log import StepLog, Trace
from ._memo import MemoKey, MemoStore
from ._requests import BudgetKind, RequestManager
from ._types import (
    AodStepOptions,
    Invocation,
    IsolationLevel,
    Outcome,
    RequestHandle,
    RequestStatus,
    RetryPolicy,
    StepCall,
    StepKey,
    StepKind,
    StepResult,
    WorkflowSpec,
)
from ._write_buffer import LocalWriteBuffer

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine

    from .._context import DBOSContext

R = TypeVar("R")

# Part of every memo contract version (§7.1).
AOD_VERSION = "aod/1.6-dbos"
# Savepoint taken when V begins; a business failure rolls back to it (§8.4).
ROUND_START = "aod_round_start"

PREPARE, VALIDATE, REPAIR = "PREPARE", "VALIDATE", "REPAIR"


class DeviationTracker:
    """Counts deviations per (step name, canonical input) over all rounds of
    a request; past the limit the request fails with NONDETERMINISTIC_STEP (§8.6)."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._counts: dict[tuple[str, bytes], int] = {}

    def record(self, call: StepCall) -> None:
        k = (call.name, call.input_bytes)
        self._counts[k] = self._counts.get(k, 0) + 1
        if self._counts[k] >= self._limit:
            raise AodError(
                Reason.NONDETERMINISTIC_STEP,
                f"{call.name} deviated {self._counts[k]} times with the same input",
                step_key=str(call.key),
            )


@dataclass(frozen=True)
class Committed:
    outcome: Outcome
    round_no: int


@dataclass(frozen=True)
class BodyResult:
    """How one run of the body ended: an outcome (a value or a business
    failure, §8.4), or an unhandled non-business error."""

    outcome: Optional[Outcome] = None
    error: Optional[Exception] = None


class Round:
    def __init__(
        self,
        *,
        round_no: int,
        handle: RequestHandle,
        spec: WorkflowSpec,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        dbos_ctx: DBOSContext,
        binding: DatabaseBinding,
        memo: MemoStore,
        requests: RequestManager,
        canon: Canonicalizer,
        config: AodConfig,
        deviations: DeviationTracker,
    ) -> None:
        self.round_no = round_no
        self.handle = handle
        self.spec = spec
        self.args = args
        self.kwargs = kwargs
        self.dbos_ctx = dbos_ctx
        self.binding = binding
        self.memo = memo
        self.requests = requests
        self.canon = canon
        self.config = config
        self.deviations = deviations
        self.log = StepLog()
        self.candidate: Optional[Trace] = None  # the trace this round validates
        self.phase: Optional[str] = None  # the phase running the body
        self.v: Optional[BusinessTx] = None
        self.buffer = LocalWriteBuffer(self)
        self.next_seq = 0  # step call sequence, reset for each run of the body (§3.3)
        self.executing: Optional[StepCall] = None  # step whose function is running now

    # --- the round ------------------------------------------------------------

    @contextmanager
    def entered(self) -> Iterator[Round]:
        """Make this round DBOSContext.aod for its duration, and roll back
        whatever is still open at the end: V after an error, or the buffer."""
        self.dbos_ctx.aod = self
        try:
            yield self
        finally:
            self.dbos_ctx.aod = None
            self.buffer.discard()
            if self.v is not None:
                self.binding.rollback(self.v)

    def prepare(self) -> Trace:
        """① Run the body from the top: db steps in the local write buffer,
        computes from the memo or the model (§4.4, §4.5). Never commits;
        returns the candidate trace, complete when the body returned or
        failed with a business error."""
        self.phase, self.log = PREPARE, StepLog()
        self.event(PREPARE, "start body")
        try:
            result = self.run_body()
        except EarlyEnd:
            self.event(PREPARE, "early end")
            self.candidate = self.log.snapshot(None, complete=False)
            return self.candidate
        finally:
            self.buffer.discard()
            self.phase = None
        if result.error is not None:
            # Only a candidate; V judges it again (§8.4).
            self.event(PREPARE, "candidate (incomplete)")
            self.candidate = self.log.snapshot(None, complete=False)
        else:
            self.event(PREPARE, "candidate")
            self.candidate = self.log.snapshot(result.outcome, complete=True)
        return self.candidate

    def validate(self, trace: Trace) -> Optional[Committed]:
        """② Open V and replay the trace's db steps in it (§4.2); compute
        entries are reused as recorded. Commits when every result matches
        and the trace is complete. Otherwise returns None with V open: the
        replayed entries stay in the log, unclaimed, for repair."""
        self.candidate, self.log = trace, StepLog()
        self.event(VALIDATE, "begin V")
        v = self.v = self.binding.begin(IsolationLevel.SERIALIZABLE, label="V")
        self.binding.savepoint(v, ROUND_START)  # for business failures (§8.4)
        for entry in trace.entries:
            call = entry.call
            if call.kind is StepKind.COMPUTE:
                if entry.result.is_error:
                    return None  # an error is not reusable
                self.event(VALIDATE, "reuse", call)
                self.log.add_replayed(call, entry.result)
                continue
            self.event(VALIDATE, "replay", call)
            try:
                out = self.execute_db(v, call)
            except RetryableDbError as exc:
                raise EndRound(exc.sqlstate) from exc
            self.log.add_replayed(call, out)
            if not out.same_as(entry.result):
                self.event(VALIDATE, "differs", call)
                self.deviations.record(call)
                return None  # deviation point
        if trace.complete and trace.outcome is not None:
            return self.commit(VALIDATE, trace.outcome)
        return None

    def repair(self) -> Optional[Committed]:
        """③ Run the body from the top in the same V (§4.3). Commits when the
        body finishes. Returns None when a compute missed the memo; V has
        then been rolled back and the next round starts with prepare."""
        self.phase = REPAIR
        self.event(REPAIR, "start body")
        try:
            result = self.run_body()
        except NeedsPrepare:
            return None
        finally:
            self.phase = None
        if result.error is not None:
            # Unhandled non-business error while in V: the request fails (§8.4).
            raise AodError(
                Reason.BODY_ERROR, repr(result.error), round_no=self.round_no
            ) from result.error
        assert result.outcome is not None
        self.log.require_all_claimed()
        return self.commit(REPAIR, result.outcome)

    # --- step calls from the DBOS dispatch points ------------------------------

    def call_db(
        self,
        engine: Engine,
        name: str,
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> Any:
        """An @ds.transaction() function called by the body. Its declared
        isolation level does not apply: it runs in a savepoint of V or the
        write buffer."""
        if not self.binding.same_database(engine):
            raise AodError(
                Reason.UNSUPPORTED,
                f"{name}: a datasource on another database inside an AoD workflow",
                round_no=self.round_no,
            )
        return self.call_step(StepKind.DB, name, None, fn, args, kwargs)

    def call_compute(
        self,
        name: str,
        options: Optional[AodStepOptions],
        fn: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        retry: RetryPolicy,
    ) -> Any:
        """An @DBOS.step function called by the body. Only a compute step,
        declared with aod={"kind": "compute", "version": v}, is allowed
        (Appendix A.4)."""
        if options is None or options.get("kind") != "compute":
            raise AodError(
                Reason.UNSUPPORTED,
                f"{name}: a step in an AoD workflow needs "
                'aod={"kind": "compute", "version": ...}',
                round_no=self.round_no,
            )
        if inspect.iscoroutinefunction(fn) or inspect.iscoroutinefunction(
            retry.should_retry
        ):
            raise AodError(Reason.UNSUPPORTED, f"{name}: async steps in AoD workflows")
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
        """Hand one step call to the phase running the body. Returns a
        decoded copy of the canonical result, or raises StepError for a db
        step's error result (§3.4, §4.6). Parallel groups (§3.3) are not
        implemented: steps are called one at a time."""
        if self.executing is not None:
            raise AodError(
                Reason.UNSUPPORTED,
                f"{name} called inside step {self.executing.name}",
                round_no=self.round_no,
            )
        if self.phase is None:
            raise AodError(Reason.UNSUPPORTED, f"{name} called outside the body")
        call = self._new_call(kind, name, version, fn, args, kwargs, retry)
        if self.phase == PREPARE:
            result = self._prepare_step(call)
        else:
            result = self._repair_step(call)
        if result.error is not None:
            raise StepError(result.error, str(call.key))
        assert result.value is not None
        return self.canon.decode(result.value)

    def refuse_dbos_operation(self) -> None:
        """Called by DBOSContext when the body starts any other DBOS operation:
        a child workflow, enqueue, send, recv, sleep, set_event, ... They all
        have effects outside V (Appendix A.4)."""
        raise AodError(
            Reason.UNSUPPORTED,
            "DBOS operations other than @ds.transaction() and compute steps "
            "inside an AoD workflow",
            round_no=self.round_no,
        )

    # --- what each phase does with a step call ---------------------------------

    def _prepare_step(self, call: StepCall) -> StepResult:
        """db step: run in the buffer. Compute: memo, or the model."""
        if call.kind is StepKind.DB:
            self.event(PREPARE, "run", call)
            return self.log.add(call, self.buffer.run(call)).result
        hit = self.memo_hit(call)
        if hit is not None:
            self.event(PREPARE, "memo hit", call)
            return self.log.add(call, hit).result
        result, exc = self._compute(call)
        self.log.add(call, result)
        if exc is not None:
            raise exc  # logged but never memoized (§7.3)
        return result

    def _repair_step(self, call: StepCall) -> StepResult:
        """Claim, run in V, memo hit, or stop the round."""
        if self.log.next_unclaimed_matches(call):
            self.event(REPAIR, "claim", call)
            return self.log.claim(call).result
        self.log.require_all_claimed()  # unclaimed entries and a new step: nondeterministic
        if call.kind is StepKind.DB:
            assert self.v is not None
            self.event(REPAIR, "run", call)
            try:
                return self.log.add(call, self.execute_db(self.v, call)).result
            except RetryableDbError as exc:
                raise EndRound(exc.sqlstate) from exc
        hit = self.memo_hit(call)
        if hit is not None:
            self.event(REPAIR, "memo hit", call)
            return self.log.add(call, hit).result
        self.event(REPAIR, "memo miss: roll back V, prepare next round", call)
        assert self.v is not None
        tx, self.v = self.v, None
        self.binding.rollback_confirmed(tx)  # before any real compute (§4.4)
        raise NeedsPrepare(str(call.key))

    def _compute(self, call: StepCall) -> tuple[StepResult, Optional[BaseException]]:
        """Discard the buffer, reserve budget, call the model with the step's
        retry policy, and persist the memo (§7.3)."""
        self.buffer.discard()  # no transaction is open during a real compute (§1.2)
        self.requests.check_epoch_and_reserve_budget(self.handle, BudgetKind.COMPUTE)
        self.event(PREPARE, "compute", call)
        inv = call.invocation

        def model_call() -> bytes:
            self.executing = call
            try:
                return self.canon.result_bytes(inv.fn(*inv.args, **inv.kwargs))
            finally:
                self.executing = None

        try:
            output = call_with_retry(model_call, inv.retry)
        except Exception as exc:
            return StepResult(error=_compute_error(exc)), exc
        output = self.memo.put(self.handle, self.memo_key(call), call.input_bytes, output)
        return StepResult(value=output), None

    # --- shared by the phases ------------------------------------------------

    def run_body(self) -> BodyResult:
        """Run the body once from the top, on fresh copies of its arguments.
        Round signals and AodError pass through; other exceptions become
        the result."""
        self.next_seq = 0
        body_args, body_kwargs = copy.deepcopy((self.args, self.kwargs))
        try:
            value = self.spec.body(*body_args, **body_kwargs)
        except (RoundSignal, AodError):
            raise
        except Exception as exc:
            business = self._business_outcome(exc)
            return BodyResult(error=exc) if business is None else BodyResult(outcome=business)
        return BodyResult(outcome=Outcome("value", self.canon.result_bytes(value)))

    def execute_db(self, tx: BusinessTx, call: StepCall) -> StepResult:
        """Run one db step in tx. Each execution gets fresh copies of the
        arguments, and ds.sql_session() inside it returns the step's
        controlled session."""
        inv = call.invocation
        ctx = self.dbos_ctx

        def runner(session: Any) -> Any:
            ctx.sync_ds_session, self.executing = session, call
            try:
                return inv.fn(*copy.deepcopy(inv.args), **copy.deepcopy(inv.kwargs))
            finally:
                ctx.sync_ds_session, self.executing = None, None

        return self.binding.run_in_savepoint(tx, call, runner)

    def memo_hit(self, call: StepCall) -> Optional[StepResult]:
        """The memoized result of this exact compute call, if any (§7)."""
        output = self.memo.get(self.handle, self.memo_key(call), call.input_bytes)
        return None if output is None else StepResult(value=output)

    def memo_key(self, call: StepCall) -> MemoKey:
        # FAKE: the semantic-configuration fingerprint of §7.1 is not included.
        contract = f"{call.version}|{AOD_VERSION}|{self.canon.codec.name}"
        return MemoKey(
            self.handle.tenant_id,
            self.handle.request_id,
            call.name,
            contract,
            self.canon.digest(call.input_bytes),
        )

    def commit(self, phase: str, outcome: Outcome) -> Committed:
        """Commit V with its terminal state (§8.3). A business failure first
        undoes the round's writes and is committed as FAILED (§8.4)."""
        assert self.v is not None
        self.event(phase, "commit")
        if outcome.kind == "business_error":
            self.binding.rollback_to_savepoint(self.v, ROUND_START)
            self.binding.commit(
                self.v, self.handle, RequestStatus.FAILED, outcome, Reason.BUSINESS_ERROR
            )
        else:
            self.binding.commit(self.v, self.handle, RequestStatus.COMMITTED, outcome)
        return Committed(outcome, self.round_no)

    def event(self, phase: str, action: str, call: Optional[StepCall] = None) -> None:
        """What the round did, at DEBUG: "AoD refund-0001 r2 VALIDATE replay 3:read_refund_total"."""
        key = f" {call.key}" if call is not None else ""
        dbos_logger.debug(
            f"AoD {self.handle.request_id} r{self.round_no} {phase} {action}{key}"
        )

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
        key = StepKey(self.next_seq, name)
        self.next_seq += 1
        if kind is StepKind.DB:
            # db steps are re-executed later; keep a private copy of the arguments.
            inv = Invocation(fn, copy.deepcopy(args), copy.deepcopy(kwargs))
        else:
            inv = Invocation(fn, args, kwargs, retry)
        return StepCall(key, kind, name, version, input_bytes, inv)

    def _business_outcome(self, exc: Exception) -> Optional[Outcome]:
        """Only a db step's error result re-raised by the body, or a declared
        business exception, is a business failure (§8.4)."""
        if isinstance(exc, StepError):
            data: dict[str, Any] = {
                "kind": "step_error",
                "step_key": exc.step_key,
                "error": dataclasses.asdict(exc.error),
            }
        elif self.spec.business_errors and isinstance(exc, self.spec.business_errors):
            data = {
                "kind": "declared",
                "type": f"{type(exc).__module__}.{type(exc).__qualname__}",
                "args": list(exc.args),
            }
        else:
            return None
        return Outcome("business_error", self.canon.result_bytes(data))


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


def _compute_error(exc: BaseException) -> CanonicalError:
    text = str(exc).strip()
    return CanonicalError(
        category=type(exc).__name__,
        sqlstate=None,
        constraint=None,
        object_name=None,
        message=text.splitlines()[0] if text else type(exc).__name__,
    )
