"""AoD configuration: the "aod" entry of DBOSConfig (design §2.2)."""

from __future__ import annotations

from dataclasses import dataclass, fields
from typing import TypedDict


class AodSettings(TypedDict, total=False):
    """DBOSConfig["aod"]. database_url and tenant_id are required; the
    other keys default to the AodConfig fields of the same names."""

    database_url: str
    tenant_id: str
    max_rounds: int
    max_compute_calls: int
    deadline_seconds: float
    lease_seconds: float
    max_step_deviations: int
    conflict_backoff_seconds: float
    w_lock_timeout_ms: int
    w_statement_timeout_ms: int
    max_input_bytes: int
    max_result_bytes: int
    code_version: str
    policy_version: str


@dataclass(frozen=True)
class AodConfig:
    # The business database. V, the local write buffer and the aod_meta
    # tables are all on it; AoD workflows use only datasources on it (Appendix A.4).
    database_url: str
    tenant_id: str
    # Budgets (§4.9, §8.2), persisted in aod_request.
    max_rounds: int = 5
    max_compute_calls: int = 32
    deadline_seconds: float = 600.0
    # Execution rights (§8.2).
    lease_seconds: float = 30.0
    # A db step whose input is unchanged but keeps deviating fails the
    # request with NONDETERMINISTIC_STEP (§8.6).
    max_step_deviations: int = 3
    conflict_backoff_seconds: float = 0.05
    # The local write buffer holds real locks; keep it short (§4.5).
    w_lock_timeout_ms: int = 2_000
    w_statement_timeout_ms: int = 10_000
    # Size limits for canonical inputs and results (§3.4).
    max_input_bytes: int = 1 << 20
    max_result_bytes: int = 1 << 20
    # Recorded in aod_request; part of the request binding (Appendix B).
    code_version: str = "0"
    policy_version: str = "0"

    @staticmethod
    def from_settings(settings: AodSettings) -> AodConfig:
        known = {f.name for f in fields(AodConfig)}
        unknown = set(settings) - known
        if unknown:
            raise ValueError(f"unknown aod settings: {', '.join(sorted(unknown))}")
        return AodConfig(**settings)  # type: ignore[arg-type]
