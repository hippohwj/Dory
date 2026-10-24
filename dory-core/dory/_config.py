"""Dory configuration (design §2.2). The host passes DorySettings to
DoryRuntime; DBOS takes them from the "dory" entry of DBOSConfig, and a
LangGraph application passes them to DoryRuntime itself."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from typing import Any, Optional, TypedDict

from ._types import RetryPolicy


class ComputeRetry(TypedDict, total=False):
    """The retry of a compute step that has none of its own (§7.3): every
    exception but Dory's own is retried, up to max_attempts tries, waiting
    interval_seconds and then backoff_rate times longer each time. The
    defaults are those of RetryPolicy."""

    max_attempts: int
    interval_seconds: float
    backoff_rate: float


class DorySettings(TypedDict, total=False):
    """database_url and tenant_id are required; the other keys default to
    the DoryConfig fields of the same names."""

    database_url: str
    tenant_id: str
    engine_kwargs: dict[str, Any]
    max_attempts: int
    max_validations: int
    max_step_executions: int
    deadline_seconds: float
    max_step_deviations: int
    conflict_backoff_seconds: float
    resolve_timeout_seconds: float
    recovery_delay_seconds: float
    outside_v_lock_timeout_ms: int
    outside_v_statement_timeout_ms: int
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
    # Each attempt starts with prepare; within one, validate runs at most
    # max_validations times (each failed validate is followed by repair).
    max_attempts: int = 3
    max_validations: int = 5
    max_step_executions: int = 32
    deadline_seconds: float = 600.0
    # A step whose input is unchanged but keeps giving another result fails
    # the workflow with NONDETERMINISTIC_STEP (§8.6).
    max_step_deviations: int = 3
    conflict_backoff_seconds: float = 0.05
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
    # Size limits for canonical inputs and results (§3.4).
    max_input_bytes: int = 1 << 20
    max_result_bytes: int = 1 << 20
    # The retry of a compute step that has none of its own (§7.3), set once
    # for the application. None: such a step is tried once.
    compute_retry: Optional[RetryPolicy] = None
    # Recorded in workflow_status; part of the workflow binding (Appendix B).
    code_version: str = "0"
    policy_version: str = "0"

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
