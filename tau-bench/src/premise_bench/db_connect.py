

import os

from premise_bench.db_compat import (
    MySQLConnectionCompat,
    ODBCConnectionCompat,
)
from premise_bench.mysql_db_connect import (
    MYSQL_CONFIG,
    connect_mysql,
)
from premise_bench.odbc_db_connect import (
    POSTGRES_ODBC_CONFIG,
    connect_odbc,
)


def connect_db(
    database: str | None = None,
    *,
    autocommit: bool = False,
):
    backend = os.getenv(
        "TAU2_DB_BACKEND",
        "postgres",
    ).lower()

    if backend == "postgres":
        if database is None:
            database = POSTGRES_ODBC_CONFIG["database"]

        conn = connect_odbc(
            database=database,
            autocommit=autocommit,
        )
        return ODBCConnectionCompat(conn)

    if backend == "mysql":
        if database is None:
            database = MYSQL_CONFIG["database"]

        conn = connect_mysql(
            database=database,
            autocommit=autocommit,
        )
        return MySQLConnectionCompat(conn)

    raise ValueError(
        f"Unsupported TAU2_DB_BACKEND: {backend}"
    )
    
def materialize_airline_db(source_db):
    backend = os.getenv("TAU2_DB_BACKEND", "postgres").lower()

    if backend == "postgres":
        from premise_bench.airline_to_odbc import (
            materialize_airline_db as materialize,
        )
    elif backend == "mysql":
        from premise_bench.airline_to_mysql import (
            materialize_airline_db as materialize,
        )
    else:
        raise ValueError(f"Unsupported TAU2_DB_BACKEND: {backend}")

    return materialize(source_db)