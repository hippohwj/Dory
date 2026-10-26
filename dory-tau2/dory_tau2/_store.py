"""Where the simulations' business data live: the airline tables on the
business database, and the Dory runtime that runs each simulation.

τ² starts every simulation from the same database (its IDs for new
reservations and certificates assume it). So by default each simulation
gets a copy of its own, made from a template that `setup` writes from τ²'s
db.json:

    PostgreSQL  one database; the template is a schema (tau2_airline), each
                simulation a schema copied from it and dropped afterwards;
                one Dory runtime for all of them
    SQLite      the template is a database file; each simulation a copy of
                it, next to it, with a Dory runtime of its own (tests and
                trying things out only)

With isolation "shared" every simulation works on the template itself, as
concurrent agents on one airline would.
"""

from __future__ import annotations

import shutil
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import sqlalchemy as sa
from dory import DoryRuntime, DorySettings
from tau2.domains.airline.data_model import FlightDB
from tau2.domains.airline.utils import AIRLINE_DB_PATH

from . import airline

SIMULATION, SHARED = "simulation", "shared"

# A τ² simulation makes dozens of model calls and runs for minutes; Dory's
# defaults are sized for short workflows.
TAU2_SETTINGS: DorySettings = {
    "max_step_executions": 1000,
    "deadline_seconds": 3600.0,
    "max_input_bytes": 16 << 20,
    "max_result_bytes": 16 << 20,
    "compute_retry": {"max_attempts": 3, "interval_seconds": 2.0, "backoff_rate": 2.0},
}


@dataclass
class Slot:
    """One simulation's place: its runtime and its airline tables."""

    name: str
    runtime: DoryRuntime
    tables: airline.AirlineTables
    engine: sa.Engine  # for reading the tables outside the workflow

    @property
    def database_url(self) -> str:
        return self.runtime.config.database_url


class Store:
    """The business database of a run of τ² on Dory."""

    def __init__(
        self,
        database_url: str,
        *,
        template: str = "tau2_airline",
        isolation: str = SIMULATION,
        tenant_id: Optional[str] = None,
        settings: Optional[DorySettings] = None,
        keep: bool = False,
    ) -> None:
        if isolation not in (SIMULATION, SHARED):
            raise ValueError(f"isolation must be {SIMULATION!r} or {SHARED!r}, not {isolation!r}")
        self.url = sa.engine.make_url(database_url)
        self.sqlite = self.url.get_backend_name() == "sqlite"
        if self.sqlite and not self.url.database:
            raise ValueError("a SQLite store needs a database file, not an in-memory database")
        self.template = template
        self.isolation = isolation
        self.tenant_id = tenant_id or f"tau2-{uuid.uuid4().hex[:8]}"
        self.settings: DorySettings = {**TAU2_SETTINGS, **(settings or {})}
        self.keep = keep
        self.engine = sa.create_engine(self.url, pool_size=2) if not self.sqlite else sa.create_engine(self.url)
        self._runtime: Optional[DoryRuntime] = None
        self._lock = threading.Lock()

    # --- setup ------------------------------------------------------------------

    def setup(self, db: Optional[FlightDB] = None) -> None:
        """Write τ²'s airline database (or db) into the template, replacing
        what was there, and create Dory's tables."""
        db = db or FlightDB.load(AIRLINE_DB_PATH)
        with self.engine.begin() as conn:
            airline.materialize(conn, self._template_tables(), db)
        if not self.sqlite:
            self.runtime().migrate()

    def _template_tables(self) -> airline.AirlineTables:
        return airline.tables(None if self.sqlite else self.template)

    def runtime(self) -> DoryRuntime:
        """The Dory runtime on the business database (PostgreSQL)."""
        with self._lock:
            if self._runtime is None:
                self._runtime = DoryRuntime(self._settings(self.url))
            return self._runtime

    def _settings(self, url: sa.URL) -> DorySettings:
        return {
            **self.settings,
            "database_url": url.render_as_string(hide_password=False),
            "tenant_id": self.tenant_id,
        }

    # --- one simulation -----------------------------------------------------------

    @contextmanager
    def open(self, name: str) -> Iterator[Slot]:
        """The slot of one simulation, removed when it closes (unless keep)."""
        if self.sqlite:
            yield from self._sqlite_slot(name)
        else:
            yield from self._postgres_slot(name)

    def _postgres_slot(self, name: str) -> Iterator[Slot]:
        runtime = self.runtime()
        if self.isolation == SHARED:
            yield Slot(name, runtime, self._template_tables(), self.engine)
            return
        tables = airline.tables(f"{self.template}_{name}")
        with self.engine.begin() as conn:
            airline.copy_tables(conn, self._template_tables(), tables)
        try:
            yield Slot(name, runtime, tables, self.engine)
        finally:
            if not self.keep:
                with self.engine.begin() as conn:
                    conn.execute(sa.text(f'DROP SCHEMA IF EXISTS "{tables.schema}" CASCADE'))

    def _sqlite_slot(self, name: str) -> Iterator[Slot]:
        template = Path(str(self.url.database))
        if self.isolation == SHARED:
            path = template
        else:
            path = template.with_name(f"{template.stem}-{name}{template.suffix}")
            shutil.copyfile(template, path)
        url = self.url.set(database=str(path))
        runtime = DoryRuntime(self._settings(url))
        engine = sa.create_engine(url)
        try:
            yield Slot(name, runtime, airline.tables(), engine)
        finally:
            runtime.destroy()
            engine.dispose()
            if self.isolation != SHARED and not self.keep:
                path.unlink(missing_ok=True)

    def close(self) -> None:
        if self._runtime is not None:
            self._runtime.destroy()
        self.engine.dispose()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
