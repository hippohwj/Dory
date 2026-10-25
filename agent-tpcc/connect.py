import os

from db_compat import (
    MySQLConnectionCompat,
    ODBCConnectionCompat,
)
from mysql_connect import (
    MYSQL_CONFIG,
    connect_mysql,
)
from postgres_connect import (
    POSTGRES_CONFIG,
    connect_postgres,
)


def connect_db(
    database: str | None = None,
    *,
    autocommit: bool = False,
):
    backend = os.getenv(
        "TPCC_DB_BACKEND",
        "postgres",
    ).lower()

    if backend == "postgres":
        if database is None:
            database = POSTGRES_CONFIG["database"]

        conn = connect_postgres(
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
        f"Unsupported TPCC_DB_BACKEND: {backend}"
    )