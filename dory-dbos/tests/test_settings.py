"""DBOSConfig["dory"]: the adapter's own settings and unknown ones, and the
engine Dory opens on the business database.

On PostgreSQL the engine's pool and connection settings default to those of
DBOS's system database engine, with the application name "dory".
The setting engine_kwargs overrides them, as a connection parameter in
the URL does; a poolclass of its own leaves the pool defaults out. SQLite
gets engine_kwargs only.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from conftest import Business, start_dbos
from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
from dbos._dbos import _get_dbos_instance
from dbos._dory_adapter import DoryOnDBOS


def dory_engine() -> sa.Engine:
    return _get_dbos_instance()._dory.dory.engine


def parameters(engine: sa.Engine) -> dict[str, str]:
    """The libpq parameters of a connection of the engine (psycopg)."""
    with engine.connect() as conn:
        return dict(conn.connection.dbapi_connection.info.get_parameters())  # type: ignore[union-attr]


def define_note_workflow(business: Business) -> Any:
    """A Dory workflow that writes one row, and the function that reads the rows."""
    table = f"{business.prefix}notes"
    with business.engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE TABLE {table} (k text PRIMARY KEY)")
    ds = SQLAlchemyDatasource.create(business.url)

    @ds.transaction()
    def write(key: str) -> None:
        ds.sql_session().execute(sa.text(f"INSERT INTO {table} VALUES (:k)"), {"k": key})

    @DBOS.workflow(dory=True)
    def wf(key: str) -> str:
        write(key)
        return key

    def rows() -> list[str]:
        with business.engine.connect() as conn:
            return [r[0] for r in conn.exec_driver_sql(f"SELECT k FROM {table}")]

    return wf, rows


def host(tmp_path: Path, **settings: Any) -> DoryOnDBOS:
    url = f"sqlite:///{tmp_path / 'business.sqlite'}"
    return DoryOnDBOS({"database_url": url, **settings}, sys_db=None)  # type: ignore[arg-type]


def test_the_adapters_settings_and_dorys(tmp_path: Path) -> None:
    plain = host(tmp_path)
    assert (plain.once.tenant_id, plain.retry, plain.recovery_delay_seconds) == ("default", None, 30.0)
    assert plain.dory.config.K == 100
    set_ = host(
        tmp_path, tenant_id="shop", compute_retry={"max_attempts": 5}, recovery_delay_seconds=1, K=7
    )
    assert (set_.once.tenant_id, set_.recovery_delay_seconds) == ("shop", 1.0)
    assert set_.retry is not None and set_.retry.max_attempts == 5
    assert set_.dory.config.K == 7


def test_unknown_settings_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown dory settings: pool_size"):
        host(tmp_path, pool_size=3)
    with pytest.raises(ValueError, match="unknown dory compute_retry settings: retries"):
        host(tmp_path, compute_retry={"retries": 3})


def test_postgresql_defaults(pg_dbos: None) -> None:
    DBOS.launch()
    engine = dory_engine()
    assert isinstance(engine.pool, sa.QueuePool)
    assert (engine.pool.size(), engine.pool.timeout()) == (20, 30)
    assert engine.pool._max_overflow == 0
    params = parameters(engine)
    assert (params["application_name"], params["connect_timeout"]) == ("dory", "10")


def test_engine_kwargs_override_the_defaults(
    pg_dbos: None, pg_business: Business, tenant: str, tmp_path: Path
) -> None:
    start_dbos(
        pg_business,
        tenant,
        tmp_path,
        engine_kwargs={"pool_size": 3, "connect_args": {"application_name": "refunds"}},
    )
    wf, rows = define_note_workflow(pg_business)
    DBOS.launch()
    engine = dory_engine()
    assert engine.pool.size() == 3  # type: ignore[attr-defined]
    params = parameters(engine)
    assert (params["application_name"], params["connect_timeout"]) == ("refunds", "10")
    with SetWorkflowID(f"wf-{uuid.uuid4().hex[:8]}"):
        assert wf("a") == "a"
    assert rows() == ["a"]


def test_a_parameter_in_the_url_overrides_its_default(
    pg_dbos: None, pg_business: Business, tenant: str, tmp_path: Path
) -> None:
    url = sa.make_url(pg_business.url).update_query_dict({"application_name": "from-url"})
    start_dbos(pg_business, tenant, tmp_path, database_url=url.render_as_string(hide_password=False))
    DBOS.launch()
    params = parameters(dory_engine())
    assert (params["application_name"], params["connect_timeout"]) == ("from-url", "10")


def test_a_pool_class_of_its_own(dbos: None, business: Business, tenant: str, tmp_path: Path) -> None:
    """Every business transaction gets a new connection, and the commit guard
    is set up on each."""
    start_dbos(business, tenant, tmp_path, engine_kwargs={"poolclass": sa.NullPool})
    wf, rows = define_note_workflow(business)
    DBOS.launch()
    assert isinstance(dory_engine().pool, sa.NullPool)
    with SetWorkflowID(f"wf-{uuid.uuid4().hex[:8]}"):
        assert wf("a") == "a"
    assert rows() == ["a"]
