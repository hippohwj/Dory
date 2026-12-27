"""The DBMSs Dory has a binding for, by SQLAlchemy's name for them."""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa

from ._binding import DatabaseBinding
from ._codec import Canonicalizer
from ._config import DoryConfig
from ._mssql import SQLServerBinding
from ._postgresql import PostgreSQLBinding
from ._sqlite import SQLiteBinding

BINDINGS: dict[str, type[DatabaseBinding[Any]]] = {
    "postgresql": PostgreSQLBinding,
    "mssql": SQLServerBinding,
    "sqlite": SQLiteBinding,
}


def open_binding(config: DoryConfig, canon: Canonicalizer) -> DatabaseBinding[Any]:
    """The binding of the business database, by its URL."""
    name = sa.engine.make_url(config.database_url).get_backend_name()
    if name not in BINDINGS:
        raise ValueError(f"Dory has no database binding for {name}: only for {', '.join(BINDINGS)}")
    return BINDINGS[name](config, canon)
