"""AoD configuration (design §2.2). Replaces the `aod` entry the 1.5 design
put into DBOSConfig, since DBOS itself is not modified."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AodConfig:
    tenant_id: str
    # Budgets (§4.9, §8.2), persisted in aod_request.
    max_rounds: int = 5
    max_compute_calls: int = 32
    deadline_seconds: float = 600.0
    # Execution rights (§8.2).
    lease_seconds: float = 30.0
    # A db task whose input is unchanged but keeps deviating fails the
    # request with NONDETERMINISTIC_TASK (§8.6).
    max_task_deviations: int = 3
    # Compute retries are configured per task on @aod.compute (RetryPolicy).
    conflict_backoff_seconds: float = 0.05
    # W segments hold real locks; keep them short (§4.5).
    w_lock_timeout_ms: int = 2_000
    w_statement_timeout_ms: int = 10_000
    # Size limits for canonical inputs and results (§3.4).
    max_input_bytes: int = 1 << 20
    max_result_bytes: int = 1 << 20
    # Recorded in aod_request; part of the request binding (Appendix B).
    code_version: str = "0"
    policy_version: str = "0"
