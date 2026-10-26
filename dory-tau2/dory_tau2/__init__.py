"""Dory for τ²-bench: each τ² simulation runs as one Dory workflow on
PostgreSQL, its tool calls committing together, once, or not at all.

    store = dory_tau2.Store("postgresql+psycopg://...")
    store.setup()                      # τ²'s airline database, as the template
    dory_tau2.install(store)           # then run τ² as usual in this process

Or from the command line: python -m dory_tau2 setup|run|report. τ²'s model
calls are compute steps, its airline tool calls db steps on SQL tables
(airline.py); τ² itself is not changed (_adapter.py).
"""

from ._adapter import DoryEnvironment, DoryTau2, Ledger, install, sql_session, uninstall
from ._store import SHARED, SIMULATION, TAU2_SETTINGS, Slot, Store

__all__ = [
    "SHARED",
    "SIMULATION",
    "TAU2_SETTINGS",
    "DoryEnvironment",
    "DoryTau2",
    "Ledger",
    "Slot",
    "Store",
    "install",
    "sql_session",
    "uninstall",
]
