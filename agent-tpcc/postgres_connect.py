import os
import pyodbc


POSTGRES_CONFIG = {
    "driver": os.getenv(
        "TPCC_POSTGRES_ODBC_DRIVER",
        "PostgreSQL Unicode",
    ),
    "server": os.getenv(
        "TPCC_POSTGRES_HOST",
        "localhost",
    ),
    "port": int(
        os.getenv("TPCC_POSTGRES_PORT", "5432")
    ),
    "user": os.getenv(
        "TPCC_POSTGRES_USER",
        "junhaohu",
    ),
    "password": os.getenv(
        "TPCC_POSTGRES_PASSWORD",
        "",
    ),
    "database": os.getenv(
        "TPCC_POSTGRES_DATABASE",
        "tpcc",
    ),
}


def connect_postgres(
    database: str | None = None,
    *,
    autocommit: bool = False,
):
    config = POSTGRES_CONFIG

    if database is None:
        database = config["database"]

    connection_string = ";".join([
        f"DRIVER={{{config['driver']}}}",
        f"SERVER={config['server']}",
        f"PORT={config['port']}",
        f"DATABASE={database}",
        f"UID={config['user']}",
        f"PWD={config['password']}",
    ]) + ";"

    return pyodbc.connect(
        connection_string,
        autocommit=autocommit,
    )