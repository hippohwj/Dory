"""dory-tau2: the foreground is τ²'s own orchestrator on the dory_tau2
adapter (one simulation, one Dory workflow; generate() a compute step, each
tool call a db step); the background calls the Dory Runtime interface
directly, as the adapter does: each read and the write a db step, each
reasoning stage a compute step."""

from __future__ import annotations

import uuid
from typing import Any, Callable

from dory import _runtime as dory
from dory._types import RetryPolicy

from .. import _adapter
from .._store import SHARED, Store
from . import workload
from .context import Run

COMPUTE = frozenset({"agent_response", "user_simulator_response", "reason_flight", "reason_reservation"})


class CoreMethod:
    name = "dory-tau2"

    def start(self, run: Run) -> None:
        self.store = Store(
            run.database_url, template=run.namespace, isolation=SHARED,
            tenant_id=run.tenant, settings=run.dory_settings(),
        )
        self.runtime = self.store.runtime()
        self.runtime.migrate()
        self.url = self.runtime.config.database_url
        self.tables, self.delay = run.tables, run.params.reasoning_delay
        _adapter.install(self.store)

    def stop(self) -> None:
        _adapter.uninstall()
        self.store.close()

    def is_compute(self, name: str) -> bool:
        return name in COMPUTE

    def dory_id(self, workflow_id: str) -> str:
        """The adapter names a simulation's workflow after its task and ID."""
        return "tau2/airline/7/task7" if workflow_id == workload.FOREGROUND else workflow_id

    def foreground(self, run: Run) -> dict[str, Any]:
        orchestrator = workload.scripted_orchestrator(run.llm_base_url, run.params, workload.FOREGROUND)
        simulation = orchestrator.run()  # a Dory workflow while the adapter is installed
        return {"tools": workload.transcript_tools(simulation.messages),
                "termination": str(simulation.termination_reason)}

    def background(self, run: Run, worker: int) -> dict[str, Any]:
        return self.runtime.run(
            f"background-{worker}", uuid.uuid4().hex, "background", self._background, (worker,), {}
        )

    def _background(self, worker: int) -> dict[str, Any]:
        status = self._db("read_flight", workload.read_flight_status)
        self._compute("reason_flight", workload.reason, worker, self.delay, workload.flight_facts(status))
        facts = self._db("read_reservation", workload.read_reservation_facts)
        self._compute("reason_reservation", workload.reason, worker, self.delay,
                      workload.reservation_facts(facts))
        current = self._db("read_counter", workload.read_counter, worker)
        self._db("write_counter", workload.write_counter, worker, current + 1)
        return workload.increment(worker)

    def _db(self, name: str, fn: Callable[..., Any], *args: Any) -> Any:
        t = self.tables
        return dory.run_db_step(name, lambda session, a, kw: fn(session, t, *a), args, {}, self.url)

    def _compute(self, name: str, fn: Callable[..., Any], *args: Any) -> Any:
        return dory.run_compute_step(name, {}, fn, args, {}, RetryPolicy())
