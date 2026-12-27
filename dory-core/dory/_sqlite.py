"""SQLite's database binding, a stand-in for tests: no isolation levels
(SQLite's transactions are serializable anyway; V uses BEGIN IMMEDIATE to
exclude other writers), no timeouts of a private transaction, no check of
deferred constraints before COMMIT, no commit guard (a raw COMMIT in a Data
call commits), and "database is locked" stands in for a lock timeout."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Optional

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

from ._binding import BusinessTx, DatabaseBinding
from ._sqlstate import CONNECTION_LOST, LOCK_TIMEOUT, Driver, register_driver
from ._types import Call


class SQLiteBinding(DatabaseBinding[BusinessTx]):
    _writes = "SELECT total_changes()"  # the connection's
    completion_table = "dory_meta_completion"
    _completed_at = "CURRENT_TIMESTAMP"

    def _engine(self, url: sa.engine.URL, kwargs: dict[str, Any]) -> Engine:
        return sa.create_engine(url, **kwargs)

    def _open(self, conn: Connection, private: bool, calls: Sequence[Call]) -> BusinessTx:
        tx = BusinessTx(conn, conn.begin())
        conn.exec_driver_sql("BEGIN" if private else "BEGIN IMMEDIATE")
        return tx

    def in_transaction(self, conn: Connection) -> Optional[bool]:
        try:
            found = getattr(conn.connection.dbapi_connection, "in_transaction", None)
        except Exception:
            return None
        return found if isinstance(found, bool) else None

    def connect(self) -> Connection:
        return self.engine.connect()

    def create_completion_table(self) -> None:
        with self.engine.begin() as conn:
            conn.exec_driver_sql(_CREATE_COMPLETION)


class _SQLite(Driver):
    def sqlstate(self, orig: BaseException, invalidated: bool) -> Optional[str]:
        if invalidated:
            return CONNECTION_LOST
        return LOCK_TIMEOUT if "database is locked" in str(orig) else None


register_driver("sqlite3", _SQLite())

_CREATE_COMPLETION = f"""
CREATE TABLE IF NOT EXISTS {SQLiteBinding.completion_table} (
  tenant_id text NOT NULL, workflow_id text NOT NULL, name text NOT NULL,
  input_digest text NOT NULL, status text NOT NULL, codec text NOT NULL,
  output blob NOT NULL, completed_at text NOT NULL,
  PRIMARY KEY (tenant_id, workflow_id)
)
"""
