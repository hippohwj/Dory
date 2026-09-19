import os

import pyodbc


POSTGRES_ODBC_CONFIG = {
    "driver": os.getenv(
        "TAU2_POSTGRES_ODBC_DRIVER",
        "PostgreSQL Unicode",
    ),
    "server": os.getenv(
        "TAU2_POSTGRES_HOST",
        "localhost",
    ),
    "port": int(
        os.getenv("TAU2_POSTGRES_PORT", "5432")
    ),
    "user": os.getenv(
        "TAU2_POSTGRES_USER",
        "",  
    ),
    "password": os.getenv(
        "TAU2_POSTGRES_PASSWORD",
        "",
    ),
    "database": os.getenv(
        "TAU2_POSTGRES_DATABASE",
        "tau2_airline",
    ),
    "maintenance_database": os.getenv(
        "TAU2_POSTGRES_MAINTENANCE_DATABASE",
        "postgres",
    ),
}


def _escape_odbc_value(value: object) -> str:
    """
    Escape a value used inside an ODBC connection string.
    """
    text = str(value)
    return "{" + text.replace("}", "}}") + "}"


def _build_connection_string(database: str) -> str:
    config = POSTGRES_ODBC_CONFIG

    return ";".join(
        [
            f"DRIVER={{{config['driver']}}}",
            f"SERVER={config['server']}",
            f"PORT={config['port']}",
            f"DATABASE={database}",
            f"UID={config['user']}",
            f"PWD={config['password']}",
        ]
    ) + ";"


def connect_odbc(
    database: str | None = None,
    *,
    autocommit: bool = False,
) -> pyodbc.Connection:
    """
    Return a native pyodbc.Connection.

    If database is None, connect to the PostgreSQL maintenance database.
    """
    if database is None:
        database = POSTGRES_ODBC_CONFIG["maintenance_database"]

    return pyodbc.connect(
        _build_connection_string(database),
        autocommit=autocommit,
    )