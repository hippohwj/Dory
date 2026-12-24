"""Dory configuration (design §2.2). The host passes DorySettings to
DoryRuntime; DBOS takes them from the "dory" entry of DBOSConfig, and a
LangGraph application passes them to DoryRuntime itself."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from typing import Any, Literal, Optional, TypedDict

from ._types import RetryPolicy


class ComputeRetry(TypedDict, total=False):
    """The retry of a compute step that has none of its own (§7.3): every
    exception but Dory's own is retried, up to max_attempts tries, waiting
    interval_seconds and then backoff_rate times longer each time. The
    defaults are those of RetryPolicy."""

    max_attempts: int
    interval_seconds: float
    backoff_rate: float


REPAIR_MODES = ("reuse", "prefix")
EARLY_VALIDATION = ("off", "observe", "repair")


class DorySettings(TypedDict, total=False):
    """database_url and tenant_id are required; the other keys default to
    the DoryConfig fields of the same names."""

    database_url: str
    tenant_id: str
    engine_kwargs: dict[str, Any]
    max_attempts: int
    max_validations: Optional[int]
    max_step_executions: int
    deadline_seconds: float
    max_step_deviations: Optional[int]
    repair_mode: Literal["reuse", "prefix"]
    early_validation: Literal["off", "observe", "repair"]
    replay_writers_only: bool
    progress_stall_seconds: float
    conflict_backoff_seconds: float
    conflict_backoff_max_seconds: float
    max_concurrent_validates: Optional[int]
    resolve_timeout_seconds: float
    recovery_delay_seconds: float
    outside_v_lock_timeout_ms: int
    outside_v_statement_timeout_ms: int
    outside_v_lock_backoff_seconds: float
    outside_v_lock_backoff_max_seconds: float
    max_input_bytes: int
    max_result_bytes: int
    compute_retry: ComputeRetry
    code_version: str
    policy_version: str


@dataclass(frozen=True)
class DoryConfig:
    # The business database. V, the transactions outside V and the dory_meta
    # tables are all on it; db steps use only it (Appendix A.4).
    database_url: str
    tenant_id: str
    # Keyword arguments for SQLAlchemy's create_engine() when Dory opens
    # database_url (pool size, connect_args, ...). On PostgreSQL they
    # override Dory's defaults, which are those of DBOS's system database.
    engine_kwargs: Mapping[str, Any] = field(default_factory=dict)
    # Budgets (§4.9, §8.2), persisted in dory_meta.workflow_status.
    # An execution makes one attempt: prepare, then validate again after each
    # failure (with a repair after a deviation) as long as the database makes
    # progress (_progress.py): a validate that failed while someone else
    # committed was contention, and the workflow waits for its turn. With
    # max_validations set, the workflow fails after that many validates
    # anyway. max_attempts bounds the attempts over all executions of the
    # workflow, such as its recoveries after a crash.
    max_attempts: int = 3
    max_validations: Optional[int] = None
    max_step_executions: int = 32
    deadline_seconds: float = 600.0
    # A db step whose changed result changed a compute step's request though
    # nothing was committed on the database since it read fails the workflow
    # with NONDETERMINISTIC_STEP (§8.6). With max_step_deviations set, so does
    # one that did it that many times with the same input, whatever the
    # reason. A changed result that changes no request is no deviation.
    max_step_deviations: Optional[int] = None
    # What repair does from the deviation on (§4.4). "reuse", the default: a
    # compute step whose request is unchanged takes its old result again.
    # "prefix": from the first changed request on every step runs again, as
    # in the base protocol; for measuring what the reuse saves.
    repair_mode: str = "reuse"
    # Early validation (§4.5): each transaction outside V re-executes the
    # run's earlier db steps; compare their results with the memo. "off", the
    # default: they are not compared. "observe": a mismatch is logged and
    # nothing else changes. "repair": the run ends at the first mismatch that
    # others' commits explain, and repair starts from that step at once,
    # without V.
    early_validation: str = "off"
    # What a transaction outside V re-executes before its db step (§4.5). Off,
    # the default: every earlier db step of the run. On: only the earlier ones
    # that write; Dory counts the rows each db step changes and leaves out
    # the ones that changed none and bound no handle. V always runs every
    # step. Three things to know. Early validation finds a change by
    # re-executing the reads, so while it is on nothing is left out. What a
    # step leaves in the transaction without changing a row (SET LOCAL or
    # set_config, a sequence's currval) does not reach the later steps outside
    # V. And counting costs a transaction outside V two short queries for each
    # step it measures.
    replay_writers_only: bool = False
    # When validate keeps failing and nothing at all is committed on the
    # database for this long, the workflow fails with STALLED.
    progress_stall_seconds: float = 30.0
    # A V that met a conflict or a timing error is not begun again at once:
    # the workflow waits this long after the attempt's first such error,
    # twice as long after each further one, up to the maximum, at a random
    # time in the second half of that. 0 for no wait.
    conflict_backoff_seconds: float = 0.05
    conflict_backoff_max_seconds: float = 1.0
    # How many workflows of this process may have a V open at once; the others
    # wait for their turn before they begin one. A process's workflows are
    # threads that share one Python interpreter: with many Vs open each is
    # slow, stays open longer and meets more conflicts, and validating again
    # makes the others slower still, until few of them commit. None for no
    # limit. A V that waits for a row lock keeps its place.
    max_concurrent_validates: Optional[int] = 4
    # RESOLVING (§8.5): how long to wait for a V whose COMMIT acknowledgement
    # was lost to end, after ending its session, before giving up with
    # UNKNOWN_OUTCOME; also how long to wait for the workflow's row when an
    # execution takes the workflow over.
    resolve_timeout_seconds: float = 30.0
    # After UNKNOWN_OUTCOME the host leaves the workflow pending and runs it
    # again, under the same workflow ID, after this long (§8.5).
    recovery_delay_seconds: float = 30.0
    # A transaction outside V holds real locks while it runs; keep it short (§4.5).
    outside_v_lock_timeout_ms: int = 2_000
    outside_v_statement_timeout_ms: int = 10_000
    # A transaction outside V that met a conflict (40001) or gave up a lock
    # wait (55P03) is not run again at once: the lock is still held, or the
    # row is still being written, and when every workflow that wants the row
    # comes back at once, their retries keep the one that has it from
    # finishing. The attempt waits first: this long after its first such
    # error, twice as long after each further one, up to the maximum (the
    # count goes on to the attempt's end, also after a transaction outside
    # V ran through); the wait is a random time in the second half of
    # that, so that the workflows do not come back together. 0 for no wait.
    outside_v_lock_backoff_seconds: float = 0.2
    outside_v_lock_backoff_max_seconds: float = 4.0
    # Size limits for canonical inputs and results (§3.4).
    max_input_bytes: int = 1 << 20
    max_result_bytes: int = 1 << 20
    # The retry of a compute step that has none of its own (§7.3), set once
    # for the application. None: such a step is tried once.
    compute_retry: Optional[RetryPolicy] = None
    # Recorded in workflow_status; part of the workflow binding (Appendix B).
    code_version: str = "0"
    policy_version: str = "0"

    def __post_init__(self) -> None:
        if self.max_concurrent_validates is not None and self.max_concurrent_validates < 1:
            raise ValueError(
                "dory max_concurrent_validates must be at least 1, or None for no limit,"
                f" not {self.max_concurrent_validates!r}"
            )
        if self.repair_mode not in REPAIR_MODES:
            raise ValueError(
                f"dory repair_mode must be one of {', '.join(REPAIR_MODES)}, not {self.repair_mode!r}"
            )
        if self.early_validation not in EARLY_VALIDATION:
            raise ValueError(
                f"dory early_validation must be one of {', '.join(EARLY_VALIDATION)},"
                f" not {self.early_validation!r}"
            )

    @staticmethod
    def from_settings(settings: DorySettings) -> DoryConfig:
        known = {f.name for f in fields(DoryConfig)}
        unknown = set(settings) - known
        if unknown:
            raise ValueError(f"unknown dory settings: {', '.join(sorted(unknown))}")
        values: dict[str, Any] = dict(settings)
        if "compute_retry" in values:
            values["compute_retry"] = _compute_retry(values["compute_retry"])
        return DoryConfig(**values)


def _compute_retry(settings: ComputeRetry) -> RetryPolicy:
    unknown = set(settings) - set(ComputeRetry.__annotations__)
    if unknown:
        raise ValueError(f"unknown dory compute_retry settings: {', '.join(sorted(unknown))}")
    return RetryPolicy(retries_allowed=True, **settings)
