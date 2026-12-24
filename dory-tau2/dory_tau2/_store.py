"""Where the simulations' business data live: the airline tables on the
business database, and the Dory that runs each simulation.

τ² starts every simulation from the same database (its IDs for new
reservations and certificates assume it). So by default each simulation
gets a copy of its own, made from a template that `setup` writes from τ²'s
db.json:

    PostgreSQL  one database; the template is a schema (tau2_airline), each
                simulation a schema copied from it and dropped afterwards;
                one Dory for all of them
    SQLite      the template is a database file; each simulation a copy of
                it, next to it, with a Dory of its own (tests and
                trying things out only)

With isolation "shared" every simulation works on the template itself, as
concurrent agents on one airline would.
"""

from __future__ import annotations

import shutil
import threading
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import sqlalchemy as sa
from dory import Dory, DorySettings, Once, RetryPolicy
from tau2.domains.airline.data_model import FlightDB
from tau2.domains.airline.utils import AIRLINE_DB_PATH

from . import airline

SIMULATION, SHARED = "simulation", "shared"

# A τ² simulation makes dozens of model calls and runs for minutes; Dory's
# defaults are sized for short workflows.
TAU2_SETTINGS: DorySettings = {
    "deadline_seconds": 3600.0,
    "max_input_bytes": 16 << 20,
    "max_result_bytes": 16 << 20,
    # the user simulator does not see the tool calls: after a deviation most of
    # its requests are the same
    "repair_mode": "selective_reuse",
}
COMPUTE_RETRY = {"max_attempts": 3, "interval_seconds": 2.0, "backoff_rate": 2.0}


@dataclass
class Slot:
    """One simulation's place: its Dory and its airline tables."""

    name: str
    once: Once
    tables: airline.AirlineTables
    engine: sa.Engine  # for reading the tables outside the workflow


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
        compute_retry: Optional[Mapping[str, Any]] = COMPUTE_RETRY,
        keep: bool = False,
    ) -> None:
        """settings are Dory's (TAU2_SETTINGS without them); compute_retry is
        how a failed model call is tried again."""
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
        self.compute_retry = RetryPolicy.of(compute_retry)
        self.keep = keep
        self.engine = sa.create_engine(self.url, pool_size=2) if not self.sqlite else sa.create_engine(self.url)
        self._once: Optional[Once] = None
        self._lock = threading.Lock()

    # --- setup ------------------------------------------------------------------

    def setup(self, db: Optional[FlightDB] = None) -> None:
        """Write τ²'s airline database (or db) into the template, replacing
        what was there, and create Dory's tables."""
        db = db or FlightDB.load(AIRLINE_DB_PATH)
        with self.engine.begin() as conn:
            airline.materialize(conn, self._template_tables(), db)
        if not self.sqlite:
            self.once().migrate()

    def _template_tables(self) -> airline.AirlineTables:
        return airline.tables(None if self.sqlite else self.template)

    def once(self) -> Once:
        """Dory on the business database (PostgreSQL)."""
        with self._lock:
            if self._once is None:
                self._once = self._dory(self.url)
            return self._once

    def _dory(self, url: sa.URL) -> Once:
        return Once(Dory(url.render_as_string(hide_password=False), **self.settings), self.tenant_id)

    # --- one simulation -----------------------------------------------------------

    @contextmanager
    def open(self, name: str) -> Iterator[Slot]:
        """The slot of one simulation, removed when it closes (unless keep)."""
        if self.sqlite:
            yield from self._sqlite_slot(name)
        else:
            yield from self._postgres_slot(name)

    def _postgres_slot(self, name: str) -> Iterator[Slot]:
        once = self.once()
        if self.isolation == SHARED:
            yield Slot(name, once, self._template_tables(), self.engine)
            return
        tables = airline.tables(f"{self.template}_{name}")
        with self.engine.begin() as conn:
            airline.copy_tables(conn, self._template_tables(), tables)
        try:
            yield Slot(name, once, tables, self.engine)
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
        once = self._dory(url)
        engine = sa.create_engine(url)
        try:
            yield Slot(name, once, airline.tables(), engine)
        finally:
            once.dory.close()
            engine.dispose()
            if self.isolation != SHARED and not self.keep:
                path.unlink(missing_ok=True)

    def close(self) -> None:
        if self._once is not None:
            self._once.dory.close()
        self.engine.dispose()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
