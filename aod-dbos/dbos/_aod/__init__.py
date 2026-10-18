"""AoD inside DBOS: speculative agent transactions on PostgreSQL.

An application writes ordinary DBOS code and marks two things:

    DBOS(config={"name": "refund-agent", "system_database_url": SYS_DB,
                 "aod": {"database_url": DSN, "tenant_id": "shop"}})
    ds = SQLAlchemyDatasource.create(DSN)

    @ds.transaction()                                    # unchanged: a db step
    def read_order(order_id): ... ds.sql_session() ...

    @DBOS.step(aod={"kind": "compute", "version": "review-v1"})   # a compute step
    def review_refund(order): ...

    @DBOS.workflow(aod=True)                             # one AoD transaction
    def refund_agent(customer_id, order_id): ...

Everything the workflow writes commits once, in one SERIALIZABLE
transaction, or not at all. From this module (`from dbos import aod`):
stable_id, migrate, register_projection, and the errors an AoD workflow
raises.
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
