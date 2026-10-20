"""AoD: speculative agent transactions on PostgreSQL.

An AoD workflow is a function whose step calls, db steps (SQL on the
business database) and compute steps (usually model calls), commit once, in
one SERIALIZABLE transaction, or not at all. A host framework runs it
through the AoD Runtime interface (_runtime.py), which takes only plain
values and AoD's own types. In this package the host is DBOS
(dbos/_aod_adapter.py): an application marks @DBOS.workflow(aod=True) and
@DBOS.step(aod={"version": v}), and @ds.transaction() functions are its db
steps.

From this module (`from dbos import aod`): stable_id, migrate,
register_projection, the option and settings types, and the errors an AoD
workflow raises.
"""

from __future__ import annotations

from typing import Any, Callable

import sqlalchemy as sa

from ._binding import migrate_engine
from ._config import AodSettings
from ._errors import AodError, CanonicalError, Reason, StepError
from ._ids import stable_id
from ._runtime import projector
from ._types import AodStepOptions, AodWorkflowOptions


def migrate(database_url: str) -> None:
    """Create or upgrade the aod_meta tables on the business database
    (Appendix B). Run at deployment."""
    engine = sa.create_engine(database_url)
    try:
        migrate_engine(engine)
    finally:
        engine.dispose()


def register_projection(typ: type, rule: Callable[[Any], Any]) -> None:
    """Keep only the fields of `typ` that affect a step's result (§7.2).
    Rules run before the generic ones; later registrations win."""
    projector.register(typ, rule)


__all__ = [
    "AodError",
    "AodSettings",
    "AodStepOptions",
    "AodWorkflowOptions",
    "CanonicalError",
    "Reason",
    "StepError",
    "migrate",
    "register_projection",
    "stable_id",
]
