"""What a method gets for one run of the workload."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import dory
from dory import DorySettings

from .. import airline
from .workload import Params


class Audits:
    """The foreground's tool calls in its committed transaction, as
    SQLAirlineTools saw them (airline.observe): those of the last V."""

    def __init__(self) -> None:
        self._entries: list[dict[str, Any]] = []

    def __call__(self, entry: dict[str, Any]) -> None:
        run = dory.current()
        if run is None or not run.in_v:
            return  # outside V, in transactions that are rolled back
        if dory.data_call_number() == 1:  # another V began
            self._entries = []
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
        """Dory with the reference's deadline and room for a conversation's
        messages."""
        return {
            "K": self.params.K,
            "repair_mode": "selective_reuse",
            "deadline_seconds": self.params.deadline,
            "max_input_bytes": 16 << 20,
            "max_result_bytes": 16 << 20,
            # every workflow may hold V or a transaction outside V at once
            "engine_kwargs": {"pool_size": 2 * (self.params.workers + 1) + 4},
        }
