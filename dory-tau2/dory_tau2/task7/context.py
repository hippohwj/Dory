"""What a method gets for one run of the workload."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from dory import DorySettings
from dory._attempt import current_attempt

from .. import airline
from .workload import Params


class Audits:
    """The foreground's tool calls in its committed transaction, as
    SQLAirlineTools saw them (airline.observe): those replayed in the last V."""

    def __init__(self) -> None:
        self._entries: list[dict[str, Any]] = []
        self._v: Any = None

    def __call__(self, entry: dict[str, Any]) -> None:
        attempt = current_attempt()
        if attempt is None or attempt.v is None:
            return  # prepare and repair run outside V, in transactions rolled back
        if attempt.v is not self._v:
            self._v, self._entries = attempt.v, []
        self._entries.append(entry)

    def committed(self) -> list[dict[str, Any]]:
        return list(self._entries)


@dataclass
class Run:
    """One method's run of the workload on its own copy of the airline tables."""

    method: str
    run_id: str
    params: Params
    database_url: str
    namespace: str
    tables: airline.AirlineTables
    tenant: str
    llm_base_url: str
    audits: Audits = field(default_factory=Audits)

    def dory_settings(self) -> DorySettings:
        """Dory with the reference's deadline, one attempt, and room for a
        conversation's steps and messages. Validation goes on while others
        commit, unless the params cap it."""
        p = self.params
        caps: DorySettings = {}
        if p.dory_max_validations is not None:
            caps["max_validations"] = p.dory_max_validations
        if p.max_step_deviations is not None:
            caps["max_step_deviations"] = p.max_step_deviations
        return {
            **caps,
            "max_attempts": 1,
            "deadline_seconds": p.deadline,
            "max_step_executions": 1000,
            "max_input_bytes": 16 << 20,
            "max_result_bytes": 16 << 20,
            # every workflow may hold V or a transaction outside V and update
            # its status at once
            "engine_kwargs": {"pool_size": 2 * (self.params.workers + 1) + 4},
        }
